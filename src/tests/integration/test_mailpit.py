"""Live SMTP integration tests backed by Mailpit via ``pytest-databases``."""

import pytest
from pytest_databases.docker.mailpit import MailpitService

from litestar_email import EmailConfig, EmailMessage, EmailMultiAlternatives, SMTPConfig

pytestmark = [pytest.mark.anyio, pytest.mark.integration]


async def test_smtp_plain_delivery_html_headers_and_attachment(mailpit_inbox: MailpitService) -> None:
    """Test sending HTML, plain text, custom headers, and an attachment to Mailpit."""
    config = EmailConfig(
        backend=SMTPConfig(**mailpit_inbox.connection_config),
        from_email="sender@example.com",
        from_name="Litestar Mail",
    )
    message = EmailMultiAlternatives(
        subject="Mailpit HTML Notice",
        body="Plain body",
        html_body="<p>HTML body</p>",
        to=["alice@example.com"],
        headers={"X-Trace-Id": "mailpit-trace-1"},
        attachments=[("note.txt", b"hello mailpit", "text/plain")],
    )

    async with config.provide_service() as mailer:
        assert await mailer.send_message(message) == 1

    captured = mailpit_inbox.wait_for_messages(1, timeout=5.0)
    assert len(captured) == 1
    message_id = captured[0]["ID"]

    detail = mailpit_inbox.get_message(message_id)
    assert detail["Subject"] == "Mailpit HTML Notice"
    assert "Plain body" in detail["Text"]
    assert "<p>HTML body</p>" in detail["HTML"]
    assert [att["FileName"] for att in detail["Attachments"]] == ["note.txt"]

    headers = mailpit_inbox.get_message_headers(message_id)
    assert headers.get("X-Trace-Id") == ["mailpit-trace-1"]


async def test_smtp_authenticated_delivery(mailpit_inbox: MailpitService) -> None:
    """Test authenticated SMTP login against Mailpit."""
    config = EmailConfig(
        backend=SMTPConfig(
            host=mailpit_inbox.host, port=mailpit_inbox.port, username="mailer@example.com", password="test-password"
        ),
        from_email="mailer@example.com",
    )

    async with config.provide_service() as mailer:
        assert await mailer.send_message(EmailMessage(subject="Auth OK", body="Signed in", to=["bob@example.com"])) == 1

    captured = mailpit_inbox.wait_for_messages(1, timeout=5.0)
    assert [msg["Subject"] for msg in captured] == ["Auth OK"]


async def test_smtp_reuses_connection_for_multiple_messages(mailpit_inbox: MailpitService) -> None:
    """Test delivering multiple messages over a single managed EmailService session."""
    config = EmailConfig(backend=SMTPConfig(**mailpit_inbox.connection_config), from_email="sender@example.com")

    async with config.provide_service() as mailer:
        assert await mailer.send_message(EmailMessage(subject="First", body="One", to=["a@example.com"])) == 1
        assert await mailer.send_message(EmailMessage(subject="Second", body="Two", to=["b@example.com"])) == 1

    captured = mailpit_inbox.wait_for_messages(2, timeout=5.0)
    assert {msg["Subject"] for msg in captured} == {"First", "Second"}
