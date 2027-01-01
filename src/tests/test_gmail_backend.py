"""Tests for GmailBackend and GmailConfig."""

import base64
import email
import json
import threading
from typing import Any
from unittest.mock import MagicMock, patch

import httpx2
import pytest

from litestar_email import EmailMessage, EmailMultiAlternatives, GmailBackend, GmailConfig, get_backend
from litestar_email.exceptions import EmailAuthenticationError, EmailRateLimitError, MissingDependencyError
from litestar_email.transports.httpx2 import Httpx2Transport
from litestar_email.utils import dependencies

pytestmark = pytest.mark.anyio


def _mock_transport_factory(handler: Any) -> type[Httpx2Transport]:
    """Return an ``Httpx2Transport`` subclass backed by ``httpx2.MockTransport``."""

    class _InjectedTransport(Httpx2Transport):
        __slots__ = ()

        def __init__(self) -> None:
            super().__init__(transport=httpx2.MockTransport(handler))

    return _InjectedTransport


async def test_gmail_backend_send_with_static_token() -> None:
    """Test GmailBackend sends base64url RFC 5322 MIME with Bearer token."""
    captured: dict[str, Any] = {}

    def handler(request: httpx2.Request) -> httpx2.Response:
        captured["url"] = str(request.url)
        captured["auth"] = request.headers.get("authorization")
        captured["body"] = json.loads(request.content.decode("utf-8"))
        return httpx2.Response(200, json={"id": "msg_123"})

    config = GmailConfig(access_token="test-oauth-static", http_transport=_mock_transport_factory(handler))
    message = EmailMultiAlternatives(
        subject="Hello Gmail",
        body="Plain body",
        html_body="<p>HTML body</p>",
        from_email="sender@example.com",
        to=["recipient@example.com"],
        headers={"X-Origin": "test"},
    )

    backend = get_backend(config)
    async with backend:
        sent = await backend.send_messages([message])

    assert sent == 1
    assert captured["url"] == "https://gmail.googleapis.com/gmail/v1/users/me/messages/send"
    assert captured["auth"] == "Bearer test-oauth-static"
    raw_bytes = base64.urlsafe_b64decode(captured["body"]["raw"])
    parsed = email.message_from_bytes(raw_bytes)
    assert parsed["Subject"] == "Hello Gmail"
    assert parsed["X-Origin"] == "test"


async def test_gmail_backend_create_draft_and_custom_api_url() -> None:
    """Test GmailBackend hits drafts endpoint with nested message payload when create_draft=True."""
    captured: dict[str, Any] = {}

    def handler(request: httpx2.Request) -> httpx2.Response:
        captured["url"] = str(request.url)
        captured["body"] = json.loads(request.content.decode("utf-8"))
        return httpx2.Response(200, json={"id": "draft_1"})

    async def async_token() -> str:
        return "test-oauth-async"

    config = GmailConfig(
        token_provider=async_token,
        user_id="owner@example.com",
        api_url="http://localhost:9000/",
        create_draft=True,
        http_transport=_mock_transport_factory(handler),
    )
    async with GmailBackend(config=config) as backend:
        sent = await backend.send_messages([EmailMessage(subject="Draft", body="Hi", to=["r@example.com"])])

    assert sent == 1
    assert captured["url"] == "http://localhost:9000/gmail/v1/users/owner%40example.com/drafts"
    assert "raw" in captured["body"]["message"]


async def test_gmail_backend_empty_token_provider_raises_auth_error() -> None:
    """Test empty token returned from token_provider raises EmailAuthenticationError."""
    config = GmailConfig(
        token_provider=lambda: "", http_transport=_mock_transport_factory(lambda _req: httpx2.Response(200))
    )
    async with GmailBackend(config=config) as backend:
        with pytest.raises(EmailAuthenticationError, match="empty access token"):
            await backend.send_messages([EmailMessage(subject="s", body="b", to=["r@example.com"])])


async def test_gmail_backend_empty_static_access_token_raises_auth_error() -> None:
    """Test explicit empty static access_token raises EmailAuthenticationError instead of using ADC."""
    config = GmailConfig(access_token="", http_transport=_mock_transport_factory(lambda _req: httpx2.Response(200)))
    with patch("google.auth.default") as default_mock:
        async with GmailBackend(config=config) as backend:
            with pytest.raises(EmailAuthenticationError, match="Gmail access_token must not be empty"):
                await backend.send_messages([EmailMessage(subject="s", body="b", to=["r@example.com"])])
    default_mock.assert_not_called()


def test_gmail_backend_requires_google_auth_for_adc(monkeypatch: pytest.MonkeyPatch) -> None:
    """Test GmailBackend requires google-auth only when no access_token or token_provider is supplied."""
    monkeypatch.setattr(dependencies, "_dependency_cache", {"google.auth": False, "httpx2": True})
    with pytest.raises(MissingDependencyError, match="google-auth"):
        GmailBackend()

    backend = GmailBackend(config=GmailConfig(access_token="static"))
    assert backend is not None


async def test_gmail_backend_adc_with_delegated_user() -> None:
    """Test GmailBackend applies with_subject() and refreshes expired ADC credentials."""
    captured: dict[str, Any] = {}

    def handler(request: httpx2.Request) -> httpx2.Response:
        captured["auth"] = request.headers.get("authorization")
        return httpx2.Response(200, json={"id": "adc_1"})

    delegated_creds = MagicMock()
    delegated_creds.valid = False
    delegated_creds.token = None

    loop_tid = threading.get_ident()
    refresh_tids: list[int] = []

    def _refresh(_req: Any) -> None:
        refresh_tids.append(threading.get_ident())
        delegated_creds.valid = True
        delegated_creds.token = "test-oauth-delegated"

    delegated_creds.refresh.side_effect = _refresh

    root_creds = MagicMock()
    root_creds.with_subject.return_value = delegated_creds

    config = GmailConfig(delegated_user="delegate@example.com", http_transport=_mock_transport_factory(handler))

    with patch("google.auth.default", return_value=(root_creds, "proj")) as default_mock:
        async with GmailBackend(config=config) as backend:
            sent = await backend.send_messages([EmailMessage(subject="ADC", body="Body", to=["r@example.com"])])

    assert sent == 1
    default_mock.assert_called_once()
    root_creds.with_subject.assert_called_once_with("delegate@example.com")
    assert captured["auth"] == "Bearer test-oauth-delegated"
    assert len(refresh_tids) == 1
    assert refresh_tids[0] != loop_tid


@pytest.mark.parametrize("status_code", [401, 403])
async def test_gmail_backend_auth_http_errors(status_code: int) -> None:
    """Test 401 and 403 responses raise EmailAuthenticationError."""
    config = GmailConfig(
        access_token="bad",
        http_transport=_mock_transport_factory(lambda _req: httpx2.Response(status_code, text="denied")),
    )
    async with GmailBackend(config=config) as backend:
        with pytest.raises(EmailAuthenticationError, match="denied"):
            await backend.send_messages([EmailMessage(subject="s", body="b", to=["r@example.com"])])


async def test_gmail_backend_rate_limit() -> None:
    """Test 429 response raises EmailRateLimitError with parsed retry_after."""
    config = GmailConfig(
        access_token="tok",
        http_transport=_mock_transport_factory(
            lambda _req: httpx2.Response(429, headers={"Retry-After": "15"}, text="quota")
        ),
    )
    async with GmailBackend(config=config) as backend:
        with pytest.raises(EmailRateLimitError) as excinfo:
            await backend.send_messages([EmailMessage(subject="s", body="b", to=["r@example.com"])])
    assert excinfo.value.retry_after == 15
