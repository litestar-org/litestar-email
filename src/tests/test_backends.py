"""Tests for backend registry, factory, console, and in-memory backends."""

import logging
from io import StringIO
from pathlib import Path
from typing import Any

import pytest

from litestar_email import (
    EmailConfig,
    EmailMessage,
    FileBackend,
    FileConfig,
    GmailBackend,
    GmailConfig,
    get_backend,
    get_backend_class,
    list_backends,
)
from litestar_email.backends import ConsoleBackend, InMemoryBackend
from litestar_email.exceptions import EmailDeliveryError
from litestar_email.utils import ensure_botocore

pytestmark = pytest.mark.anyio


def test_list_backends() -> None:
    """Test that list_backends returns all registered backends."""
    backends = list_backends()
    for name in ("console", "file", "gmail", "mailgun", "memory", "resend", "sendgrid", "ses", "smtp"):
        assert name in backends


@pytest.mark.parametrize(
    ("name", "expected"),
    [("console", ConsoleBackend), ("memory", InMemoryBackend), ("file", FileBackend), ("gmail", GmailBackend)],
)
def test_get_backend_class_by_name(name: str, expected: type[Any]) -> None:
    """Test getting a backend class by short name."""
    assert get_backend_class(name) is expected


def test_get_backend_class_by_path() -> None:
    """Test getting a backend class by full import path."""
    cls = get_backend_class("litestar_email.backends.console.ConsoleBackend")
    assert cls is ConsoleBackend


def test_get_backend_class_unknown() -> None:
    """Test that unknown backend raises ValueError."""
    with pytest.raises(ValueError, match="Unknown backend"):
        get_backend_class("unknown")


def test_get_backend_instance() -> None:
    """Test getting an instantiated backend."""
    backend = get_backend("console")
    assert isinstance(backend, ConsoleBackend)
    assert backend.fail_silently is False


def test_get_backend_with_fail_silently() -> None:
    """Test backend respects fail_silently parameter."""
    backend = get_backend("console", fail_silently=True)
    assert backend.fail_silently is True


def test_get_backend_uses_config_defaults() -> None:
    """Test that config defaults are applied to backend."""
    config = EmailConfig(backend="console", from_email="noreply@example.com", from_name="Litestar", fail_silently=True)
    backend = get_backend("console", config=config)

    assert backend.fail_silently is True
    assert backend._default_from_email == "noreply@example.com"
    assert backend._default_from_name == "Litestar"


def test_config_get_backend_returns_backend() -> None:
    """Test EmailConfig.get_backend returns a backend instance."""
    config = EmailConfig(backend="memory")
    backend = config.get_backend()
    assert isinstance(backend, InMemoryBackend)


def test_config_get_backend_file_and_gmail(tmp_path: Path) -> None:
    """Test factory dispatches FileConfig and GmailConfig to their backends."""
    file_backend = EmailConfig(backend=FileConfig(path=tmp_path)).get_backend()
    assert isinstance(file_backend, FileBackend)

    gmail_backend = EmailConfig(backend=GmailConfig(access_token="tok")).get_backend()
    assert isinstance(gmail_backend, GmailBackend)


def test_ensure_botocore_exported_from_utils() -> None:
    """Test ensure_botocore is re-exported from litestar_email.utils."""
    assert callable(ensure_botocore)


async def test_console_backend_sends_to_stream() -> None:
    """Test that ConsoleBackend writes to the stream."""
    stream = StringIO()
    backend = ConsoleBackend(stream=stream)

    message = EmailMessage(
        subject="Test Subject", body="Test body", from_email="sender@example.com", to=["recipient@example.com"]
    )

    count = await backend.send_messages([message])
    assert count == 1

    output = stream.getvalue()
    assert "Test Subject" in output
    assert "sender@example.com" in output
    assert "recipient@example.com" in output
    assert "Test body" in output


async def test_console_backend_fail_silently_on_write_error(caplog: pytest.LogCaptureFixture) -> None:
    """Test ConsoleBackend logs and suppresses write failures when fail_silently=True."""

    class FailingStream(StringIO):
        def write(self, _text: str) -> int:
            msg = "stream write failed"
            raise OSError(msg)

    message = EmailMessage(subject="Sub", body="sensitive-body-token", to=["recipient@example.com"])

    silent_backend = ConsoleBackend(stream=FailingStream(), fail_silently=True)
    with caplog.at_level(logging.WARNING, logger="litestar_email.backends.console"):
        assert await silent_backend.send_messages([message]) == 0
    assert len(caplog.records) == 1
    assert caplog.records[0].exc_info is not None
    assert "sensitive-body-token" not in caplog.text

    loud_backend = ConsoleBackend(stream=FailingStream(), fail_silently=False)
    with pytest.raises((OSError, EmailDeliveryError)):
        await loud_backend.send_messages([message])


async def test_memory_backend_stores_messages() -> None:
    """Test that InMemoryBackend stores messages in outbox."""
    InMemoryBackend.clear()

    backend = InMemoryBackend()
    message = EmailMessage(subject="Test Subject", body="Test body", to=["recipient@example.com"])

    count = await backend.send_messages([message])
    assert count == 1
    assert len(InMemoryBackend.outbox) == 1
    assert InMemoryBackend.outbox[0].subject == "Test Subject"


async def test_memory_backend_clear() -> None:
    """Test that InMemoryBackend.clear() empties the outbox."""
    InMemoryBackend.clear()

    backend = InMemoryBackend()
    message = EmailMessage(subject="Test", body="Body", to=["test@example.com"])
    await backend.send_messages([message])

    assert len(InMemoryBackend.outbox) == 1
    InMemoryBackend.clear()
    assert len(InMemoryBackend.outbox) == 0


async def test_backend_context_manager() -> None:
    """Test that backends support async context manager protocol."""
    InMemoryBackend.clear()

    message = EmailMessage(subject="Test", body="Body", to=["test@example.com"])

    async with InMemoryBackend() as backend:
        await backend.send_messages([message])

    assert len(InMemoryBackend.outbox) == 1


async def test_console_backend_with_alternatives() -> None:
    """Test that ConsoleBackend outputs alternative content."""
    stream = StringIO()
    backend = ConsoleBackend(stream=stream)

    message = EmailMessage(subject="Test", body="Plain text", to=["test@example.com"])
    message.attach_alternative("<h1>HTML</h1>", "text/html")

    await backend.send_messages([message])

    output = stream.getvalue()
    assert "text/html" in output
    assert "<h1>HTML</h1>" in output


async def test_console_backend_with_attachments() -> None:
    """Test that ConsoleBackend lists attachments."""
    stream = StringIO()
    backend = ConsoleBackend(stream=stream)

    message = EmailMessage(subject="Test", body="Body", to=["test@example.com"])
    message.attach("file.pdf", b"content", "application/pdf")

    await backend.send_messages([message])

    output = stream.getvalue()
    assert "file.pdf" in output
    assert "application/pdf" in output
