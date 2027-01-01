"""Live HTTP API and SMTP integration tests backed by MailDotNull via ``pytest-databases``."""

import pytest
from pytest_databases.docker.maildotnull import MailDotNullService

from litestar_email import (
    EmailConfig,
    EmailMessage,
    EmailMultiAlternatives,
    MailgunConfig,
    ResendConfig,
    SendGridConfig,
    SESConfig,
    SMTPConfig,
)
from litestar_email.exceptions import EmailRateLimitError

pytestmark = [pytest.mark.anyio, pytest.mark.integration]


@pytest.mark.parametrize("http_transport", ["httpx", "httpx2", "aiohttp"])
async def test_resend_delivery(maildotnull_inbox: MailDotNullService, http_transport: str) -> None:
    """Test ResendBackend delivery against MailDotNull with custom api_url."""
    config = EmailConfig(
        backend=ResendConfig(
            api_key="re_test_key", http_transport=http_transport, api_url=maildotnull_inbox.provider_base_url("resend")
        ),
        from_email="sender@example.com",
    )
    message = EmailMultiAlternatives(
        subject=f"Resend {http_transport}", body="Plain text", html_body="<p>HTML</p>", to=["alice@example.com"]
    )

    async with config.provide_service() as mailer:
        assert await mailer.send_message(message) == 1

    captured = maildotnull_inbox.wait_for_messages(1, timeout=5.0)
    assert [msg["subject"] for msg in captured] == [f"Resend {http_transport}"]


@pytest.mark.parametrize("http_transport", ["httpx", "httpx2", "aiohttp"])
async def test_sendgrid_delivery(maildotnull_inbox: MailDotNullService, http_transport: str) -> None:
    """Test SendGridBackend delivery against MailDotNull with custom api_url."""
    config = EmailConfig(
        backend=SendGridConfig(
            api_key="SG.test_key",
            http_transport=http_transport,
            api_url=maildotnull_inbox.provider_base_url("sendgrid"),
        ),
        from_email="sender@example.com",
    )
    message = EmailMultiAlternatives(
        subject=f"SendGrid {http_transport}", body="Plain text", html_body="<p>HTML</p>", to=["bob@example.com"]
    )

    async with config.provide_service() as mailer:
        assert await mailer.send_message(message) == 1

    captured = maildotnull_inbox.wait_for_messages(1, timeout=5.0)
    assert [msg["subject"] for msg in captured] == [f"SendGrid {http_transport}"]


@pytest.mark.parametrize("http_transport", ["httpx", "httpx2", "aiohttp"])
async def test_mailgun_delivery_overrides_region(maildotnull_inbox: MailDotNullService, http_transport: str) -> None:
    """Test MailgunBackend delivery against MailDotNull with api_url overriding region."""
    config = EmailConfig(
        backend=MailgunConfig(
            api_key="key-test",
            domain="mg.example.com",
            region="eu",
            http_transport=http_transport,
            api_url=maildotnull_inbox.provider_base_url("mailgun"),
        ),
        from_email="sender@example.com",
    )
    message = EmailMessage(subject=f"Mailgun {http_transport}", body="Plain text", to=["carol@example.com"])

    async with config.provide_service() as mailer:
        assert await mailer.send_message(message) == 1

    captured = maildotnull_inbox.wait_for_messages(1, timeout=5.0)
    assert [msg["subject"] for msg in captured] == [f"Mailgun {http_transport}"]


@pytest.mark.parametrize("http_transport", ["httpx", "httpx2", "aiohttp"])
@pytest.mark.parametrize("include_attachment", [False, True])
async def test_ses_simple_and_raw_delivery(
    maildotnull_inbox: MailDotNullService, http_transport: str, include_attachment: bool
) -> None:
    """Test SESBackend Simple and Raw MIME payloads with SigV4 signing against MailDotNull."""
    config = EmailConfig(
        backend=SESConfig(
            region="us-east-1",
            aws_access_key_id="AKIAIOSFODNN7EXAMPLE",
            aws_secret_access_key="test-secret-access-key",
            endpoint_url=maildotnull_inbox.provider_base_url("ses"),
            http_transport=http_transport,
        ),
        from_email="sender@example.com",
    )
    kind = "raw" if include_attachment else "simple"
    subject = f"SES {kind} {http_transport}"
    attachments = [("report.txt", b"ses attachment", "text/plain")] if include_attachment else []
    message = EmailMessage(subject=subject, body="Plain body", to=["dave@example.com"], attachments=attachments)

    async with config.provide_service() as mailer:
        assert await mailer.send_message(message) == 1

    captured = maildotnull_inbox.wait_for_messages(1, timeout=5.0)
    assert [msg["subject"] for msg in captured] == [subject]


async def test_smtp_plain_delivery(maildotnull_inbox: MailDotNullService) -> None:
    """Test SMTPBackend plain delivery against MailDotNull."""
    config = EmailConfig(backend=SMTPConfig(**maildotnull_inbox.connection_config), from_email="sender@example.com")

    async with config.provide_service() as mailer:
        assert await mailer.send_message(EmailMessage(subject="SMTP Plain", body="Hello", to=["u@example.com"])) == 1

    captured = maildotnull_inbox.wait_for_messages(1, timeout=5.0)
    assert [msg["subject"] for msg in captured] == ["SMTP Plain"]


@pytest.mark.parametrize(("mode", "use_tls", "use_ssl"), [("starttls", True, False), ("smtps", False, True)])
async def test_smtp_tls_delivery(
    maildotnull_inbox: MailDotNullService, mode: str, use_tls: bool, use_ssl: bool
) -> None:
    """Test SMTPBackend STARTTLS and implicit SSL delivery against MailDotNull."""
    port = maildotnull_inbox.starttls_port if use_tls else maildotnull_inbox.smtps_port
    config = EmailConfig(
        backend=SMTPConfig(
            host=maildotnull_inbox.host, port=port, use_tls=use_tls, use_ssl=use_ssl, validate_certs=False
        ),
        from_email="sender@example.com",
    )

    async with config.provide_service() as mailer:
        assert await mailer.send_message(EmailMessage(subject=f"SMTP {mode}", body="Hello", to=["u@example.com"])) == 1

    captured = maildotnull_inbox.wait_for_messages(1, timeout=5.0)
    assert [msg["subject"] for msg in captured] == [f"SMTP {mode}"]


async def test_rate_limit_fault_injection_and_recovery(maildotnull_inbox: MailDotNullService) -> None:
    """Test MailDotNull rate-limit fault injection raises EmailRateLimitError and recovers on exit."""
    config = EmailConfig(
        backend=ResendConfig(api_key="re_test_key", api_url=maildotnull_inbox.provider_base_url("resend")),
        from_email="sender@example.com",
    )
    message = EmailMessage(subject="After Recovery", body="Hello", to=["u@example.com"])

    with maildotnull_inbox.error_testing(http="rate-limit"):
        async with config.provide_service() as mailer:
            with pytest.raises(EmailRateLimitError):
                await mailer.send_message(message)

    async with config.provide_service() as mailer:
        assert await mailer.send_message(message) == 1

    captured = maildotnull_inbox.wait_for_messages(1, timeout=5.0)
    assert [msg["subject"] for msg in captured] == ["After Recovery"]
