"""Tests for SMTP email backend."""

import base64
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock, patch

import aiosmtplib
import pytest

from litestar_email import EmailMessage
from litestar_email.backends.smtp import SMTPBackend
from litestar_email.config import SMTPConfig
from litestar_email.exceptions import (
    EmailAuthenticationError,
    EmailConnectionError,
    EmailDeliveryError,
    MissingDependencyError,
)
from litestar_email.utils import dependencies

pytestmark = pytest.mark.anyio


def test_smtp_backend_requires_aiosmtplib(monkeypatch: pytest.MonkeyPatch) -> None:
    """Test that SMTPBackend raises if aiosmtplib is not installed."""
    monkeypatch.setattr(dependencies, "_dependency_cache", {"aiosmtplib": False})

    with pytest.raises(MissingDependencyError, match="aiosmtplib"):
        SMTPBackend()


def test_smtp_backend_default_config() -> None:
    """Test SMTPBackend uses default config when none provided."""
    backend = SMTPBackend()
    assert backend._config.host == "localhost"
    assert backend._config.port == 25
    assert backend._config.use_tls is False
    assert backend._config.validate_certs is True
    assert backend._config.local_hostname is None


def test_smtp_backend_custom_config() -> None:
    """Test SMTPBackend accepts custom config."""
    config = SMTPConfig(
        host="smtp.example.com",
        port=587,
        username="user",
        password="pass",
        use_tls=True,
        local_hostname="mail.example.com",
        validate_certs=False,
    )
    backend = SMTPBackend(config=config)
    assert backend._config.host == "smtp.example.com"
    assert backend._config.port == 587
    assert backend._config.use_tls is True
    assert backend._config.local_hostname == "mail.example.com"
    assert backend._config.validate_certs is False


async def test_smtp_backend_open_returns_false_when_connected() -> None:
    """Test that open() returns False if already connected."""
    backend = SMTPBackend()
    backend._connection = MagicMock()

    result = await backend.open()
    assert result is False


async def test_smtp_backend_close_when_not_connected() -> None:
    """Test that close() does nothing when not connected."""
    backend = SMTPBackend()
    backend._connection = None
    await backend.close()


async def test_smtp_backend_send_empty_list() -> None:
    """Test sending empty list returns 0."""
    backend = SMTPBackend()
    assert await backend.send_messages([]) == 0


async def test_smtp_backend_send_message_not_connected() -> None:
    """Test _send_message raises if not connected."""
    backend = SMTPBackend()
    message = EmailMessage(subject="Test", body="Body", to=["test@example.com"])

    with pytest.raises(RuntimeError, match="SMTP connection not established"):
        await backend._send_message(message)


async def test_smtp_backend_builds_message_correctly() -> None:
    """Test _build_message creates proper RFC 5322 EmailMessage."""
    backend = SMTPBackend()
    message = EmailMessage(
        subject="Test Subject",
        body="Plain text body",
        from_email="sender@example.com",
        to=["recipient@example.com"],
        cc=["cc@example.com"],
        bcc=["bcc@example.com"],
        reply_to=["reply@example.com"],
        headers={"X-Custom": "header"},
    )
    message.attach_alternative("<p>HTML body</p>", "text/html")
    message.attach("file.txt", b"content", "text/plain")

    result = backend._build_message(message)

    assert result["Subject"] == "Test Subject"
    assert result["From"] == "sender@example.com"
    assert result["To"] == "recipient@example.com"
    assert result["Cc"] == "cc@example.com"
    assert result["Bcc"] == "bcc@example.com"
    assert result["Reply-To"] == "reply@example.com"
    assert result["X-Custom"] == "header"


async def test_smtp_backend_uses_default_from() -> None:
    """Test default from values are applied when message lacks from_email."""
    backend = SMTPBackend(default_from_email="noreply@example.com", default_from_name="Litestar")
    message = EmailMessage(subject="Test Subject", body="Body", to=["recipient@example.com"])

    result = backend._build_message(message)
    assert result["From"] == "Litestar <noreply@example.com>"


async def test_smtp_backend_with_mock_connection() -> None:
    """Test SMTPBackend sends messages via mocked connection."""
    backend = SMTPBackend()
    mock_smtp = AsyncMock()
    mock_smtp.send_message = AsyncMock()
    backend._connection = mock_smtp

    message = EmailMessage(subject="Test", body="Body", to=["test@example.com"])
    await backend._send_message(message)
    mock_smtp.send_message.assert_called_once()


async def test_smtp_backend_connection_error_silent_and_short_circuits_send() -> None:
    """Test connection error is suppressed when fail_silently=True and send_messages returns 0."""
    config = SMTPConfig(host="invalid.host", port=9999)
    backend = SMTPBackend(config=config, fail_silently=True)

    with patch("aiosmtplib.SMTP") as mock_smtp_class:
        mock_smtp = AsyncMock()
        mock_smtp.close = MagicMock()
        mock_smtp.connect = AsyncMock(side_effect=aiosmtplib.SMTPConnectError("Connection failed"))
        mock_smtp_class.return_value = mock_smtp

        result = await backend.open()
        assert result is False
        assert backend._connection is None
        mock_smtp.close.assert_called_once()

        sent = await backend.send_messages([EmailMessage(subject="s", body="b", to=["u@example.com"])])
        assert sent == 0
        mock_smtp.send_message.assert_not_called()


async def test_smtp_backend_connection_error_raises() -> None:
    """Test connection error raises when fail_silently=False."""
    config = SMTPConfig(host="invalid.host", port=9999)
    backend = SMTPBackend(config=config, fail_silently=False)

    with patch("aiosmtplib.SMTP") as mock_smtp_class:
        mock_smtp = AsyncMock()
        mock_smtp.close = MagicMock()
        mock_smtp.connect = AsyncMock(side_effect=aiosmtplib.SMTPConnectError("Connection failed"))
        mock_smtp_class.return_value = mock_smtp

        with pytest.raises(EmailConnectionError, match="Failed to connect"):
            await backend.open()
        mock_smtp.close.assert_called_once()


async def test_smtp_backend_aborts_connection_on_starttls_failure() -> None:
    """Test half-open connection is aborted when starttls raises."""
    config = SMTPConfig(host="smtp.example.com", port=587, use_tls=True)
    backend = SMTPBackend(config=config, fail_silently=False)

    with patch("aiosmtplib.SMTP") as mock_smtp_class:
        mock_smtp = AsyncMock()
        mock_smtp.close = MagicMock()
        mock_smtp.connect = AsyncMock()
        mock_smtp.starttls = AsyncMock(side_effect=RuntimeError("TLS handshake failed"))
        mock_smtp_class.return_value = mock_smtp

        with pytest.raises(EmailConnectionError, match="TLS handshake failed"):
            await backend.open()
        mock_smtp.close.assert_called_once()
        assert backend._connection is None


async def test_smtp_backend_auth_error_raises_and_aborts_connection() -> None:
    """Test authentication error raises EmailAuthenticationError and closes socket."""
    config = SMTPConfig(host="localhost", port=587, username="user", password="wrong")
    backend = SMTPBackend(config=config, fail_silently=False)

    with patch("aiosmtplib.SMTP") as mock_smtp_class:
        mock_smtp = AsyncMock()
        mock_smtp.close = MagicMock()
        mock_smtp.connect = AsyncMock()
        mock_smtp.starttls = AsyncMock()
        mock_smtp.login = AsyncMock(side_effect=aiosmtplib.SMTPAuthenticationError(535, "Auth failed"))
        mock_smtp_class.return_value = mock_smtp

        with pytest.raises(EmailAuthenticationError, match="authentication failed"):
            await backend.open()
        mock_smtp.close.assert_called_once()
        assert backend._connection is None


async def test_smtp_backend_xoauth2_sync_and_async_tokens() -> None:
    """Test SASL XOAUTH2 authenticates with sync and async token providers."""
    expected = base64.b64encode(b"user=sender@example.com\x01auth=Bearer tok-1\x01\x01")
    config_sync = SMTPConfig(
        host="smtp.gmail.com",
        port=587,
        username="sender@example.com",
        use_tls=True,
        oauth2_token_provider=lambda: "tok-1",
    )

    with patch("aiosmtplib.SMTP") as mock_smtp_class:
        mock_smtp = AsyncMock()
        mock_smtp.execute_command = AsyncMock(return_value=SimpleNamespace(code=235, message="Accepted"))
        mock_smtp_class.return_value = mock_smtp

        backend = SMTPBackend(config=config_sync)
        assert await backend.open() is True
        mock_smtp.execute_command.assert_awaited_once_with(b"AUTH", b"XOAUTH2", expected)
        mock_smtp.login.assert_not_called()

    async def async_provider() -> str:
        return "tok-async"

    expected_async = base64.b64encode(b"user=sender@example.com\x01auth=Bearer tok-async\x01\x01")
    config_async = SMTPConfig(
        host="smtp.gmail.com", port=587, username="sender@example.com", oauth2_token_provider=async_provider
    )
    with patch("aiosmtplib.SMTP") as mock_smtp_class:
        mock_smtp = AsyncMock()
        mock_smtp.execute_command = AsyncMock(return_value=(235, "Accepted"))
        mock_smtp_class.return_value = mock_smtp

        backend = SMTPBackend(config=config_async)
        assert await backend.open() is True
        mock_smtp.execute_command.assert_awaited_once_with(b"AUTH", b"XOAUTH2", expected_async)


async def test_smtp_backend_xoauth2_errors() -> None:
    """Test XOAUTH2 rejects missing username, empty token, and non-235 SMTP replies."""
    missing_user = SMTPConfig(host="smtp.gmail.com", port=587, oauth2_token_provider=lambda: "tok")
    with patch("aiosmtplib.SMTP") as mock_smtp_class:
        mock_smtp = AsyncMock()
        mock_smtp.close = MagicMock()
        mock_smtp_class.return_value = mock_smtp
        with pytest.raises(EmailAuthenticationError, match="requires username"):
            await SMTPBackend(config=missing_user).open()
        mock_smtp.close.assert_called_once()

    empty_tok = SMTPConfig(host="smtp.gmail.com", port=587, username="u@example.com", oauth2_token_provider=lambda: "")
    with patch("aiosmtplib.SMTP") as mock_smtp_class:
        mock_smtp = AsyncMock()
        mock_smtp.close = MagicMock()
        mock_smtp_class.return_value = mock_smtp
        with pytest.raises(EmailAuthenticationError, match="empty token"):
            await SMTPBackend(config=empty_tok).open()
        mock_smtp.close.assert_called_once()

    bad_reply = SMTPConfig(
        host="smtp.gmail.com", port=587, username="u@example.com", oauth2_token_provider=lambda: "tok"
    )
    with patch("aiosmtplib.SMTP") as mock_smtp_class:
        mock_smtp = AsyncMock()
        mock_smtp.close = MagicMock()
        mock_smtp.execute_command = AsyncMock(return_value=SimpleNamespace(code=535, message="Invalid credentials"))
        mock_smtp_class.return_value = mock_smtp
        with pytest.raises(EmailAuthenticationError, match="535"):
            await SMTPBackend(config=bad_reply).open()
        mock_smtp.close.assert_called_once()


async def test_smtp_backend_close_with_connection() -> None:
    """Test close() properly closes connection."""
    backend = SMTPBackend()
    mock_connection = AsyncMock()
    mock_connection.quit = AsyncMock()
    backend._connection = mock_connection

    await backend.close()

    mock_connection.quit.assert_called_once()
    assert backend._connection is None


async def test_smtp_backend_close_error_silent() -> None:
    """Test close() suppresses errors when fail_silently=True."""
    backend = SMTPBackend(fail_silently=True)
    mock_connection = AsyncMock()
    mock_connection.quit = AsyncMock(side_effect=Exception("Quit failed"))
    backend._connection = mock_connection

    await backend.close()
    assert backend._connection is None


async def test_smtp_backend_send_messages_with_connection_management() -> None:
    """Test send_messages properly manages connection lifecycle."""
    config = SMTPConfig(host="localhost", port=1025)
    backend = SMTPBackend(config=config)

    with patch("aiosmtplib.SMTP") as mock_smtp_class:
        mock_smtp = AsyncMock()
        mock_smtp.connect = AsyncMock()
        mock_smtp.send_message = AsyncMock()
        mock_smtp.quit = AsyncMock()
        mock_smtp_class.return_value = mock_smtp

        message = EmailMessage(subject="Test", body="Body", from_email="sender@example.com", to=["test@example.com"])

        count = await backend.send_messages([message])

        assert count == 1
        mock_smtp.connect.assert_called_once()
        mock_smtp.send_message.assert_called_once()
        mock_smtp.quit.assert_called_once()


async def test_smtp_backend_delivery_error_raises() -> None:
    """Test delivery error raises EmailDeliveryError."""
    config = SMTPConfig(host="localhost", port=1025)
    backend = SMTPBackend(config=config, fail_silently=False)

    with patch("aiosmtplib.SMTP") as mock_smtp_class:
        mock_smtp = AsyncMock()
        mock_smtp.connect = AsyncMock()
        mock_smtp.send_message = AsyncMock(side_effect=Exception("Send failed"))
        mock_smtp.quit = AsyncMock()
        mock_smtp_class.return_value = mock_smtp

        message = EmailMessage(subject="Test", body="Body", to=["test@example.com"])

        with pytest.raises(EmailDeliveryError, match="Failed to send email"):
            await backend.send_messages([message])


async def test_smtp_backend_starttls_no_double_call_and_local_hostname() -> None:
    """Test start_tls=False prevents double STARTTLS and forwards local_hostname and validate_certs."""
    config = SMTPConfig(
        host="smtp-relay.gmail.com",
        port=587,
        use_tls=True,
        use_ssl=False,
        local_hostname="app.example.com",
        validate_certs=False,
    )
    backend = SMTPBackend(config=config)

    with patch("aiosmtplib.SMTP") as mock_smtp_class:
        mock_smtp = AsyncMock()
        mock_smtp.connect = AsyncMock()
        mock_smtp.starttls = AsyncMock()
        mock_smtp_class.return_value = mock_smtp

        await backend.open()

        mock_smtp_class.assert_called_once_with(
            hostname="smtp-relay.gmail.com",
            port=587,
            timeout=30,
            use_tls=False,
            start_tls=False,
            validate_certs=False,
            local_hostname="app.example.com",
        )
        mock_smtp.starttls.assert_called_once()


async def test_smtp_backend_ssl_does_not_call_starttls() -> None:
    """Test that implicit SSL (use_ssl=True) does not trigger manual STARTTLS."""
    config = SMTPConfig(host="smtp.example.com", port=465, use_tls=False, use_ssl=True)
    backend = SMTPBackend(config=config)

    with patch("aiosmtplib.SMTP") as mock_smtp_class:
        mock_smtp = AsyncMock()
        mock_smtp.connect = AsyncMock()
        mock_smtp.starttls = AsyncMock()
        mock_smtp_class.return_value = mock_smtp

        await backend.open()

        mock_smtp_class.assert_called_once_with(
            hostname="smtp.example.com", port=465, timeout=30, use_tls=True, start_tls=False, validate_certs=True
        )
        mock_smtp.starttls.assert_not_called()


async def test_smtp_backend_no_tls_no_ssl() -> None:
    """Test plain connection without TLS or SSL does not call starttls."""
    config = SMTPConfig(host="localhost", port=25, use_tls=False, use_ssl=False)
    backend = SMTPBackend(config=config)

    with patch("aiosmtplib.SMTP") as mock_smtp_class:
        mock_smtp = AsyncMock()
        mock_smtp.connect = AsyncMock()
        mock_smtp.starttls = AsyncMock()
        mock_smtp_class.return_value = mock_smtp

        await backend.open()

        mock_smtp_class.assert_called_once_with(
            hostname="localhost", port=25, timeout=30, use_tls=False, start_tls=False, validate_certs=True
        )
        mock_smtp.starttls.assert_not_called()
