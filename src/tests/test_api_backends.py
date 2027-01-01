"""Tests for API-based email backends (Resend, SendGrid, Mailgun)."""

import json
import logging
from datetime import UTC, datetime, timedelta
from email.utils import format_datetime
from typing import Any
from unittest.mock import AsyncMock, MagicMock
from urllib.parse import unquote

import httpx
import pytest

from litestar_email import EmailConfig, EmailMessage, get_backend, list_backends
from litestar_email.backends.base import BaseEmailBackend
from litestar_email.backends.mailgun import MailgunBackend
from litestar_email.backends.resend import RESEND_API_URL, ResendBackend
from litestar_email.backends.sendgrid import SENDGRID_API_URL, SendGridBackend
from litestar_email.backends.smtp import SMTPBackend
from litestar_email.config import MailgunConfig, ResendConfig, SendGridConfig, SMTPConfig
from litestar_email.exceptions import (
    EmailAuthenticationError,
    EmailDeliveryError,
    EmailRateLimitError,
    MissingDependencyError,
)
from litestar_email.transports.httpx import HttpxTransport
from litestar_email.utils import dependencies

pytestmark = pytest.mark.anyio


def _mock_transport(handler: Any) -> type[HttpxTransport]:
    """Return an ``HttpxTransport`` subclass backed by ``httpx.MockTransport``."""

    class _InjectedTransport(HttpxTransport):
        __slots__ = ()

        def __init__(self) -> None:
            super().__init__(transport=httpx.MockTransport(handler))

    return _InjectedTransport


@pytest.mark.parametrize(
    ("raw_header", "expected"),
    [
        (None, None),
        ("", None),
        ("   ", None),
        ("60", 60),
        ("0", 0),
        ("-5", 0),
        ("2.3", 3),
        ("inf", None),
        ("-inf", None),
        ("nan", None),
        ("invalid-date", None),
    ],
)
def test_parse_retry_after_values(raw_header: str | None, expected: int | None) -> None:
    """Test Retry-After header parsing for numeric, empty, negative, float, and invalid values."""
    assert BaseEmailBackend._parse_retry_after(raw_header) == expected


def test_parse_retry_after_http_date() -> None:
    """Test Retry-After header parsing for RFC 9110 HTTP-date strings."""
    future = datetime.now(UTC) + timedelta(seconds=45)
    parsed = BaseEmailBackend._parse_retry_after(format_datetime(future, usegmt=True))
    assert parsed is not None
    assert 40 <= parsed <= 46


@pytest.mark.parametrize(
    ("backend_cls", "config_cls"),
    [(ResendBackend, ResendConfig), (SendGridBackend, SendGridConfig), (MailgunBackend, MailgunConfig)],
)
def test_api_backends_require_configured_transport(
    monkeypatch: pytest.MonkeyPatch, backend_cls: type[Any], config_cls: type[Any]
) -> None:
    """Test API backends fail fast when configured httpx, httpx2, or aiohttp extra is absent."""
    monkeypatch.setattr(dependencies, "_dependency_cache", {"httpx": False, "httpx2": True, "aiohttp": True})
    with pytest.raises(MissingDependencyError, match=r"litestar-email\[httpx\]"):
        backend_cls()

    monkeypatch.setattr(dependencies, "_dependency_cache", {"httpx": True, "httpx2": False, "aiohttp": True})
    with pytest.raises(MissingDependencyError, match=r"litestar-email\[httpx2\]"):
        backend_cls(config=config_cls(http_transport="httpx2"))

    monkeypatch.setattr(dependencies, "_dependency_cache", {"httpx": True, "httpx2": True, "aiohttp": False})
    with pytest.raises(MissingDependencyError, match="aiohttp"):
        backend_cls(config=config_cls(http_transport="aiohttp"))


def test_resend_backend_config_defaults_and_custom() -> None:
    """Test ResendBackend uses defaults and accepts custom config."""
    default_backend = ResendBackend()
    assert not default_backend._config.api_key
    assert default_backend._config.timeout == 30

    custom_backend = ResendBackend(config=ResendConfig(api_key="re_xxx", timeout=60))
    assert custom_backend._config.api_key == "re_xxx"
    assert custom_backend._config.timeout == 60


async def test_resend_backend_lifecycle() -> None:
    """Test ResendBackend open, idempotent open, close, and empty send."""
    backend = ResendBackend(config=ResendConfig(api_key="re_xxx"))
    assert await backend.send_messages([]) == 0
    await backend.close()

    assert await backend.open() is True
    assert backend._transport is not None
    assert await backend.open() is False

    await backend.close()
    assert backend._transport is None


async def test_resend_backend_send_message_not_connected() -> None:
    """Test ResendBackend._send_message raises when transport is closed."""
    backend = ResendBackend()
    message = EmailMessage(subject="Test", body="Body", to=["test@example.com"])
    with pytest.raises(RuntimeError, match="Resend transport not initialized"):
        await backend._send_message(message)


async def test_resend_backend_send_with_all_fields_and_content_type() -> None:
    """Test ResendBackend sends full JSON payload including attachment content_type."""
    captured: dict[str, Any] = {}

    def handler(request: httpx.Request) -> httpx.Response:
        captured["url"] = str(request.url)
        captured["payload"] = json.loads(request.content.decode("utf-8"))
        return httpx.Response(200, json={"id": "msg_123"})

    config = ResendConfig(api_key="re_xxx", http_transport=_mock_transport(handler))
    backend = ResendBackend(config=config)

    message = EmailMessage(
        subject="Test",
        body="Plain text",
        from_email="sender@example.com",
        to=["test@example.com"],
        cc=["cc@example.com"],
        bcc=["bcc@example.com"],
        reply_to=["reply@example.com"],
        headers={"X-Custom": "header"},
    )
    message.attach_alternative("<p>HTML</p>", "text/html")
    message.attach("file.txt", b"content", "text/plain")

    assert await backend.send_messages([message]) == 1
    assert captured["url"] == RESEND_API_URL
    payload = captured["payload"]
    assert payload["from"] == "sender@example.com"
    assert payload["to"] == ["test@example.com"]
    assert payload["cc"] == ["cc@example.com"]
    assert payload["bcc"] == ["bcc@example.com"]
    assert payload["reply_to"] == "reply@example.com"
    assert payload["text"] == "Plain text"
    assert payload["html"] == "<p>HTML</p>"
    assert payload["headers"] == {"X-Custom": "header"}
    assert len(payload["attachments"]) == 1
    assert payload["attachments"][0]["filename"] == "file.txt"
    assert payload["attachments"][0]["content_type"] == "text/plain"


async def test_resend_backend_uses_default_from_and_multiple_reply_to() -> None:
    """Test ResendBackend resolves default sender and serializes multiple reply-to addresses."""
    captured: dict[str, Any] = {}

    def handler(request: httpx.Request) -> httpx.Response:
        captured["payload"] = json.loads(request.content.decode("utf-8"))
        return httpx.Response(200, json={"id": "msg_123"})

    config = EmailConfig(
        backend=ResendConfig(api_key="re_xxx", http_transport=_mock_transport(handler)),
        from_email="noreply@example.com",
        from_name="Litestar",
    )
    backend = config.get_backend()
    message = EmailMessage(
        subject="Test", body="Body", to=["test@example.com"], reply_to=["reply1@example.com", "reply2@example.com"]
    )

    await backend.send_messages([message])
    assert captured["payload"]["from"] == "Litestar <noreply@example.com>"
    assert captured["payload"]["reply_to"] == ["reply1@example.com", "reply2@example.com"]


@pytest.mark.parametrize("status_code", [401, 403])
async def test_resend_backend_auth_error(status_code: int) -> None:
    """Test ResendBackend raises EmailAuthenticationError on 401 and 403 responses."""
    config = ResendConfig(
        api_key="bad", http_transport=_mock_transport(lambda _req: httpx.Response(status_code, text="unauthorized"))
    )
    backend = ResendBackend(config=config)
    with pytest.raises(EmailAuthenticationError, match="Resend authentication failed"):
        await backend.send_messages([EmailMessage(subject="s", body="b", to=["t@example.com"])])


async def test_resend_backend_rate_limit_and_api_error() -> None:
    """Test ResendBackend maps 429 and 400 responses without double-wrapping messages."""
    rate_cfg = ResendConfig(
        api_key="re_xxx",
        http_transport=_mock_transport(lambda _req: httpx.Response(429, headers={"Retry-After": "60"})),
    )
    with pytest.raises(EmailRateLimitError) as exc_info:
        await ResendBackend(config=rate_cfg).send_messages([EmailMessage(subject="s", body="b", to=["t@example.com"])])
    assert exc_info.value.retry_after == 60

    err_cfg = ResendConfig(
        api_key="re_xxx",
        http_transport=_mock_transport(lambda _req: httpx.Response(400, json={"message": "Invalid request"})),
    )
    with pytest.raises(EmailDeliveryError, match="Resend API error: 400"):
        await ResendBackend(config=err_cfg).send_messages([EmailMessage(subject="s", body="b", to=["t@example.com"])])


def test_sendgrid_backend_config_defaults_and_custom() -> None:
    """Test SendGridBackend uses defaults and accepts custom config."""
    default_backend = SendGridBackend()
    assert not default_backend._config.api_key
    assert default_backend._config.timeout == 30

    custom_backend = SendGridBackend(config=SendGridConfig(api_key="SG.xxx", timeout=60))
    assert custom_backend._config.api_key == "SG.xxx"
    assert custom_backend._config.timeout == 60


async def test_sendgrid_backend_open_already_connected_and_empty() -> None:
    """Test SendGridBackend returns False on open when connected and 0 on empty send."""
    backend = SendGridBackend(config=SendGridConfig(api_key="SG.xxx"))
    assert await backend.send_messages([]) == 0
    backend._transport = MagicMock()
    assert await backend.open() is False


async def test_sendgrid_backend_send_message_not_connected() -> None:
    """Test SendGridBackend._send_message raises when transport is closed."""
    backend = SendGridBackend()
    with pytest.raises(RuntimeError, match="SendGrid transport not initialized"):
        await backend._send_message(EmailMessage(subject="Test", body="Body", to=["test@example.com"]))


async def test_sendgrid_backend_send_with_all_fields() -> None:
    """Test SendGridBackend serializes full v3 JSON payload for single reply-to."""
    captured: dict[str, Any] = {}

    def handler(request: httpx.Request) -> httpx.Response:
        captured["url"] = str(request.url)
        captured["payload"] = json.loads(request.content.decode("utf-8"))
        return httpx.Response(202)

    config = SendGridConfig(api_key="SG.xxx", http_transport=_mock_transport(handler))
    backend = SendGridBackend(config=config)
    message = EmailMessage(
        subject="Test",
        body="Plain text",
        from_email="sender@example.com",
        to=["test@example.com", "test2@example.com"],
        cc=["cc@example.com"],
        bcc=["bcc@example.com"],
        reply_to=["reply@example.com"],
        headers={"X-Custom": "header"},
    )
    message.attach_alternative("<p>HTML</p>", "text/html")
    message.attach("file.txt", b"content", "text/plain")

    assert await backend.send_messages([message]) == 1
    assert captured["url"] == SENDGRID_API_URL
    payload = captured["payload"]
    assert payload["from"]["email"] == "sender@example.com"
    assert payload["subject"] == "Test"
    assert payload["personalizations"][0]["to"] == [{"email": "test@example.com"}, {"email": "test2@example.com"}]
    assert payload["personalizations"][0]["cc"] == [{"email": "cc@example.com"}]
    assert payload["personalizations"][0]["bcc"] == [{"email": "bcc@example.com"}]
    assert payload["reply_to"] == {"email": "reply@example.com"}
    assert "reply_to_list" not in payload
    assert payload["headers"] == {"X-Custom": "header"}
    assert {"type": "text/plain", "value": "Plain text"} in payload["content"]
    assert {"type": "text/html", "value": "<p>HTML</p>"} in payload["content"]
    assert payload["attachments"][0]["filename"] == "file.txt"
    assert payload["attachments"][0]["type"] == "text/plain"


async def test_sendgrid_backend_default_from_and_reply_to_list() -> None:
    """Test SendGridBackend uses reply_to_list when multiple reply-to addresses are supplied."""
    captured: dict[str, Any] = {}

    def handler(request: httpx.Request) -> httpx.Response:
        captured["payload"] = json.loads(request.content.decode("utf-8"))
        return httpx.Response(202)

    config = EmailConfig(
        backend=SendGridConfig(api_key="SG.xxx", http_transport=_mock_transport(handler)),
        from_email="noreply@example.com",
        from_name="Litestar",
    )
    message = EmailMessage(
        subject="Test", body="Body", to=["test@example.com"], reply_to=["r1@example.com", "r2@example.com"]
    )

    await config.get_backend().send_messages([message])
    payload = captured["payload"]
    assert payload["from"] == {"email": "noreply@example.com", "name": "Litestar"}
    assert "reply_to" not in payload
    assert payload["reply_to_list"] == [{"email": "r1@example.com"}, {"email": "r2@example.com"}]


async def test_sendgrid_backend_errors_and_fail_silently() -> None:
    """Test SendGridBackend error handling for 429, 401, 400, and fail_silently on 500."""
    msg = EmailMessage(subject="Test", body="Body", to=["test@example.com"])

    rate_cfg = SendGridConfig(
        api_key="SG.xxx",
        http_transport=_mock_transport(lambda _req: httpx.Response(429, headers={"Retry-After": "30"})),
    )
    with pytest.raises(EmailRateLimitError) as exc_info:
        await SendGridBackend(config=rate_cfg).send_messages([msg])
    assert exc_info.value.retry_after == 30

    auth_cfg = SendGridConfig(
        api_key="SG.bad", http_transport=_mock_transport(lambda _req: httpx.Response(401, text="invalid key"))
    )
    with pytest.raises(EmailAuthenticationError, match="SendGrid authentication failed"):
        await SendGridBackend(config=auth_cfg).send_messages([msg])

    err_cfg = SendGridConfig(
        api_key="SG.xxx",
        http_transport=_mock_transport(lambda _req: httpx.Response(400, json={"errors": [{"message": "Invalid"}]})),
    )
    with pytest.raises(EmailDeliveryError, match="SendGrid API error: 400"):
        await SendGridBackend(config=err_cfg).send_messages([msg])

    silent_cfg = SendGridConfig(
        api_key="SG.xxx", http_transport=_mock_transport(lambda _req: httpx.Response(500, text="oops"))
    )
    assert await SendGridBackend(config=silent_cfg, fail_silently=True).send_messages([msg]) == 0


def test_mailgun_backend_config_defaults_and_custom() -> None:
    """Test MailgunBackend uses defaults and accepts custom config."""
    default_backend = MailgunBackend()
    assert not default_backend._config.api_key
    assert not default_backend._config.domain
    assert default_backend._config.region == "us"
    assert default_backend._config.timeout == 30

    custom_backend = MailgunBackend(
        config=MailgunConfig(api_key="key-xxx", domain="mg.example.com", region="eu", timeout=60)
    )
    assert custom_backend._config.api_key == "key-xxx"
    assert custom_backend._config.domain == "mg.example.com"
    assert custom_backend._config.region == "eu"
    assert custom_backend._config.timeout == 60


async def test_mailgun_backend_lifecycle_and_not_connected() -> None:
    """Test MailgunBackend open, close, empty send, and uninitialized error."""
    backend = MailgunBackend(config=MailgunConfig(api_key="key-xxx", domain="mg.example.com"))
    assert await backend.send_messages([]) == 0
    await backend.close()

    with pytest.raises(RuntimeError, match="Mailgun transport not initialized"):
        await backend._send_message(EmailMessage(subject="Test", body="Body", to=["t@example.com"]))

    assert await backend.open() is True
    assert await backend.open() is False
    await backend.close()


async def test_mailgun_backend_send_with_all_fields_and_multi_reply_to() -> None:
    """Test MailgunBackend formats multipart form data including comma-joined Reply-To."""
    captured: dict[str, Any] = {}

    def handler(request: httpx.Request) -> httpx.Response:
        captured["content_type"] = request.headers.get("content-type", "")
        captured["body"] = request.content.decode("utf-8")
        return httpx.Response(200, json={"id": "<msg_123>", "message": "Queued."})

    config = MailgunConfig(api_key="key-xxx", domain="mg.example.com", http_transport=_mock_transport(handler))
    message = EmailMessage(
        subject="Test",
        body="Plain text",
        from_email="sender@example.com",
        to=["test@example.com", "test2@example.com"],
        cc=["cc@example.com"],
        bcc=["bcc@example.com"],
        reply_to=["r1@example.com", "r2@example.com"],
        headers={"X-Custom": "header"},
    )
    message.attach_alternative("<p>HTML</p>", "text/html")
    message.attach("file.txt", b"content", "text/plain")

    assert await MailgunBackend(config=config).send_messages([message]) == 1
    assert "multipart/form-data" in captured["content_type"]
    body = captured["body"]
    assert "sender@example.com" in body
    assert "test@example.com,test2@example.com" in body
    assert "cc@example.com" in body
    assert "bcc@example.com" in body
    assert "h:Reply-To" in body
    assert "r1@example.com, r2@example.com" in body
    assert "Plain text" in body
    assert "<p>HTML</p>" in body
    assert "h:X-Custom" in body
    assert "file.txt" in body


async def test_mailgun_backend_default_from_and_custom_headers() -> None:
    """Test MailgunBackend applies default sender and h: prefix on custom headers."""
    captured: dict[str, Any] = {}

    def handler(request: httpx.Request) -> httpx.Response:
        captured["body"] = unquote(request.content.decode("utf-8"))
        return httpx.Response(200, json={"id": "<msg_123>"})

    config = EmailConfig(
        backend=MailgunConfig(api_key="key-xxx", domain="mg.example.com", http_transport=_mock_transport(handler)),
        from_email="noreply@example.com",
        from_name="Litestar",
    )
    message = EmailMessage(
        subject="Test", body="Body", to=["test@example.com"], headers={"X-Custom-Id": "12345", "X-Priority": "high"}
    )

    await config.get_backend().send_messages([message])
    assert "Litestar" in captured["body"]
    assert "noreply@example.com" in captured["body"]
    assert "h:X-Custom-Id" in captured["body"]
    assert "h:X-Priority" in captured["body"]


@pytest.mark.parametrize(("region", "expected_host"), [("us", "api.mailgun.net"), ("eu", "api.eu.mailgun.net")])
async def test_mailgun_backend_regions(region: str, expected_host: str) -> None:
    """Test MailgunBackend routes US and EU regions to their respective hosts."""
    captured: dict[str, str] = {}

    def handler(request: httpx.Request) -> httpx.Response:
        captured["host"] = request.url.host
        return httpx.Response(200, json={"id": "<msg_123>"})

    config = MailgunConfig(
        api_key="key-xxx", domain="mg.example.com", region=region, http_transport=_mock_transport(handler)
    )
    await MailgunBackend(config=config).send_messages([EmailMessage(subject="Test", body="Body", to=["t@example.com"])])
    assert captured["host"] == expected_host


async def test_mailgun_backend_errors_and_fail_silently() -> None:
    """Test MailgunBackend error handling for 429, 403, 400, and fail_silently on 500."""
    msg = EmailMessage(subject="Test", body="Body", to=["test@example.com"])

    rate_cfg = MailgunConfig(
        api_key="key-xxx",
        domain="mg.example.com",
        http_transport=_mock_transport(lambda _req: httpx.Response(429, headers={"Retry-After": "60"})),
    )
    with pytest.raises(EmailRateLimitError) as exc_info:
        await MailgunBackend(config=rate_cfg).send_messages([msg])
    assert exc_info.value.retry_after == 60

    auth_cfg = MailgunConfig(
        api_key="bad",
        domain="mg.example.com",
        http_transport=_mock_transport(lambda _req: httpx.Response(403, text="forbidden")),
    )
    with pytest.raises(EmailAuthenticationError, match="Mailgun authentication failed"):
        await MailgunBackend(config=auth_cfg).send_messages([msg])

    err_cfg = MailgunConfig(
        api_key="key-xxx",
        domain="mg.example.com",
        http_transport=_mock_transport(lambda _req: httpx.Response(400, json={"message": "Invalid request"})),
    )
    with pytest.raises(EmailDeliveryError, match="Mailgun API error: 400"):
        await MailgunBackend(config=err_cfg).send_messages([msg])

    silent_cfg = MailgunConfig(
        api_key="key-xxx", domain="mg.example.com", http_transport=_mock_transport(lambda _req: httpx.Response(500))
    )
    assert await MailgunBackend(config=silent_cfg, fail_silently=True).send_messages([msg]) == 0


@pytest.mark.parametrize("status", [301, 302, 304, 307])
@pytest.mark.parametrize(
    ("backend_cls", "config_cls"),
    [(ResendBackend, ResendConfig), (SendGridBackend, SendGridConfig), (MailgunBackend, MailgunConfig)],
)
async def test_api_backends_treat_redirects_as_failures(
    backend_cls: type[Any], config_cls: type[Any], status: int
) -> None:
    """Test a 3xx response is never counted as a sent message."""
    msg = EmailMessage(subject="Test", body="Body", to=["test@example.com"])
    transport = _mock_transport(
        lambda _req: httpx.Response(status, headers={"Location": "https://mail.example.com/emails"})
    )
    config = config_cls(api_key="key", api_url="http://mail.example.com", http_transport=transport)

    with pytest.raises(EmailDeliveryError, match=f"API error: {status}"):
        await backend_cls(config=config).send_messages([msg])
    assert await backend_cls(config=config, fail_silently=True).send_messages([msg]) == 0


@pytest.mark.parametrize("mimetype", ["text/plain\r\nX-Injected: 1", "text/plain\nX-Injected: 1", "text/plain\x00"])
async def test_mailgun_backend_rejects_control_characters_in_attachment_mimetype(mimetype: str) -> None:
    """Test an attachment MIME type cannot add headers to the multipart request."""
    requests: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        requests.append(request)
        return httpx.Response(200, json={"id": "msg_123"})

    config = MailgunConfig(api_key="key-xxx", domain="mg.example.com", http_transport=_mock_transport(handler))
    msg = EmailMessage(
        subject="Test", body="Body", to=["test@example.com"], attachments=[("report.txt", b"data", mimetype)]
    )
    with pytest.raises(EmailDeliveryError) as exc_info:
        await MailgunBackend(config=config).send_messages([msg])
    assert "Invalid control character" in str(exc_info.value.__cause__)
    assert requests == []


@pytest.mark.parametrize(
    ("backend_cls", "config_cls", "extra_kwargs", "api_url", "expected_url"),
    [
        (ResendBackend, ResendConfig, {"api_key": "re_xxx"}, None, RESEND_API_URL),
        (ResendBackend, ResendConfig, {"api_key": "re_xxx"}, "", RESEND_API_URL),
        (ResendBackend, ResendConfig, {"api_key": "re_xxx"}, "http://127.0.0.1:8025", "http://127.0.0.1:8025/emails"),
        (
            ResendBackend,
            ResendConfig,
            {"api_key": "re_xxx"},
            "http://127.0.0.1:8025/proxy/",
            "http://127.0.0.1:8025/proxy/emails",
        ),
        (SendGridBackend, SendGridConfig, {"api_key": "SG.xxx"}, None, SENDGRID_API_URL),
        (SendGridBackend, SendGridConfig, {"api_key": "SG.xxx"}, "", SENDGRID_API_URL),
        (
            SendGridBackend,
            SendGridConfig,
            {"api_key": "SG.xxx"},
            "http://127.0.0.1:8025",
            "http://127.0.0.1:8025/v3/mail/send",
        ),
        (
            SendGridBackend,
            SendGridConfig,
            {"api_key": "SG.xxx"},
            "http://127.0.0.1:8025/proxy/",
            "http://127.0.0.1:8025/proxy/v3/mail/send",
        ),
        (
            MailgunBackend,
            MailgunConfig,
            {"api_key": "key-xxx", "domain": "mg.example.com", "region": "eu"},
            None,
            "https://api.eu.mailgun.net/v3/mg.example.com/messages",
        ),
        (
            MailgunBackend,
            MailgunConfig,
            {"api_key": "key-xxx", "domain": "mg.example.com", "region": "eu"},
            "",
            "https://api.eu.mailgun.net/v3/mg.example.com/messages",
        ),
        (
            MailgunBackend,
            MailgunConfig,
            {"api_key": "key-xxx", "domain": "mg.example.com", "region": "eu"},
            "http://127.0.0.1:8025",
            "http://127.0.0.1:8025/v3/mg.example.com/messages",
        ),
        (
            MailgunBackend,
            MailgunConfig,
            {"api_key": "key-xxx", "domain": "mg.example.com", "region": "eu"},
            "http://127.0.0.1:8025/proxy/",
            "http://127.0.0.1:8025/proxy/v3/mg.example.com/messages",
        ),
    ],
)
async def test_api_backends_custom_api_url(
    backend_cls: type[Any], config_cls: type[Any], extra_kwargs: dict[str, Any], api_url: str | None, expected_url: str
) -> None:
    """Test Resend, SendGrid, and Mailgun honor custom api_url overrides and preserve path prefixes."""
    captured: dict[str, str] = {}

    def handler(request: httpx.Request) -> httpx.Response:
        captured["url"] = str(request.url)
        return httpx.Response(200, json={"id": "msg_123"})

    config = config_cls(**extra_kwargs, api_url=api_url, http_transport=_mock_transport(handler))
    assert (
        await backend_cls(config=config).send_messages([
            EmailMessage(subject="Test", body="Body", to=["t@example.com"])
        ])
        == 1
    )
    assert captured["url"] == expected_url


@pytest.mark.parametrize(
    ("name", "expected_cls"),
    [("smtp", SMTPBackend), ("resend", ResendBackend), ("sendgrid", SendGridBackend), ("mailgun", MailgunBackend)],
)
def test_factory_resolution_for_provider_backends(name: str, expected_cls: type[Any]) -> None:
    """Test registered provider backends can be instantiated via get_backend."""
    assert name in list_backends()
    assert isinstance(get_backend(name), expected_cls)


def test_get_backend_with_smtp_config() -> None:
    """Test that SMTPConfig settings are forwarded via EmailConfig.get_backend."""
    config = EmailConfig(backend=SMTPConfig(host="mail.example.com", port=587))
    backend = config.get_backend()
    assert isinstance(backend, SMTPBackend)
    assert backend._config.host == "mail.example.com"
    assert backend._config.port == 587


async def test_http_api_backend_logs_suppressed_close_and_send_errors(caplog: pytest.LogCaptureFixture) -> None:
    """Test _HTTPAPIBackend logs suppressed close errors at debug and send errors at warning without bodies."""
    backend = ResendBackend(config=ResendConfig(api_key="re_xxx"), fail_silently=True)
    mock_transport = AsyncMock()
    mock_transport.close = AsyncMock(side_effect=OSError("close failed"))
    backend._transport = mock_transport

    with caplog.at_level(logging.DEBUG, logger="litestar_email.backends.base"):
        await backend.close()
    transport_after: Any = backend._transport
    assert transport_after is None
    assert [r.levelno for r in caplog.records] == [logging.DEBUG]
    assert caplog.records[0].exc_info is not None

    caplog.clear()
    failing_transport = AsyncMock()
    failing_transport.post = AsyncMock(side_effect=[EmailDeliveryError("bad"), RuntimeError("boom")])
    backend._transport = failing_transport
    messages = [
        EmailMessage(subject="s1", body="secret-api-1", to=["a@example.com"]),
        EmailMessage(subject="s2", body="secret-api-2", to=["b@example.com"]),
    ]
    with caplog.at_level(logging.WARNING, logger="litestar_email.backends.base"):
        assert await backend.send_messages(messages) == 0
    assert [r.levelno for r in caplog.records] == [logging.WARNING, logging.WARNING]
    assert all(r.exc_info is not None for r in caplog.records)
    assert "secret-api-1" not in caplog.text
    assert "secret-api-2" not in caplog.text
