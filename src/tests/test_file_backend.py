"""Tests for FileBackend and FileConfig."""

import email
import logging
from datetime import UTC, datetime
from io import StringIO
from pathlib import Path
from typing import Any, cast
from unittest.mock import patch

import pytest

from litestar_email import EmailConfig, EmailMessage, EmailMultiAlternatives, FileBackend, FileConfig
from litestar_email.backends.console import ConsoleBackend
from litestar_email.exceptions import EmailDeliveryError

pytestmark = pytest.mark.anyio


def _list_files(directory: Path) -> list[Path]:
    """Return sorted child paths for ``directory``."""
    return sorted(directory.iterdir())


def test_file_config_invalid_format_raises() -> None:
    """Test FileConfig rejects unsupported format values."""
    with pytest.raises(ValueError, match="Unsupported file format"):
        FileConfig(path="./tmp", format=cast("Any", "json"))


async def test_file_backend_writes_eml_file(tmp_path: Path) -> None:
    """Test FileBackend defaults to RFC 5322 .eml files with full headers and attachments."""
    backend = FileBackend(config=FileConfig(path=tmp_path), default_from_email="noreply@example.com")
    message = EmailMultiAlternatives(
        subject="Welcome Home!",
        body="Plain text body",
        html_body="<h1>Welcome</h1>",
        to=["user@example.com"],
        cc=["cc@example.com"],
        bcc=["bcc@example.com"],
        reply_to=["reply@example.com"],
        headers={"X-Custom": "value"},
        attachments=[("hello.txt", b"payload", "text/plain")],
    )

    count = await backend.send_messages([message])
    assert count == 1

    files = _list_files(tmp_path)
    assert len(files) == 1
    assert files[0].suffix == ".eml"
    assert files[0].name.endswith("-welcome-home.eml")

    parsed = email.message_from_bytes(files[0].read_bytes())
    assert parsed["Subject"] == "Welcome Home!"
    assert parsed["From"] == "noreply@example.com"
    assert parsed["To"] == "user@example.com"
    assert parsed["Cc"] == "cc@example.com"
    assert parsed["Bcc"] == "bcc@example.com"
    assert parsed["Reply-To"] == "reply@example.com"
    assert parsed["X-Custom"] == "value"


async def test_file_backend_text_format_matches_console_backend(tmp_path: Path) -> None:
    """Test format='text' produces output byte-identical to ConsoleBackend."""
    message = EmailMultiAlternatives(
        subject="Plain Dump",
        body="Body text",
        html_body="<p>Body</p>",
        from_email="sender@example.com",
        to=["user@example.com"],
        attachments=[("doc.pdf", b"%PDF", "application/pdf")],
    )
    stream = StringIO()
    await ConsoleBackend(stream=stream).send_messages([message])

    file_backend = FileBackend(config=FileConfig(path=tmp_path, format="text"))
    count = await file_backend.send_messages([message])
    assert count == 1

    files = _list_files(tmp_path)
    assert len(files) == 1
    assert files[0].suffix == ".txt"
    assert files[0].read_text(encoding="utf-8") == stream.getvalue()


async def test_file_backend_avoids_overwriting_same_timestamp(tmp_path: Path) -> None:
    """Test separate FileBackend instances never overwrite existing files on timestamp collisions."""
    fixed_now = datetime(2026, 1, 1, 12, 0, 0, tzinfo=UTC)
    config = EmailConfig(backend=FileConfig(path=tmp_path), from_email="noreply@example.com")

    with patch("litestar_email.backends.file.datetime") as mock_dt:
        mock_dt.now.return_value = fixed_now
        service = config.get_service()
        await service.send_message(EmailMessage(subject="Same", body="first", to=["u@example.com"]))
        await service.send_message(EmailMessage(subject="Same", body="second", to=["u@example.com"]))

    files = _list_files(tmp_path)
    assert [path.name for path in files] == ["20260101-120000-000000-same.eml", "20260101-120000-000001-same.eml"]
    assert b"first" in files[0].read_bytes()
    assert b"second" in files[1].read_bytes()


@pytest.mark.parametrize(
    ("subject", "expected_slug"),
    [("", "no-subject"), ("!!!", "no-subject"), ("Hello, World! 123", "hello-world-123"), ("a" * 80, "a" * 50)],
)
def test_file_backend_slugify(subject: str, expected_slug: str) -> None:
    """Test filename slug normalization and truncation."""
    assert FileBackend._slugify(subject) == expected_slug


async def test_file_backend_send_empty_list_does_not_create_dir(tmp_path: Path) -> None:
    """Test sending an empty list returns 0 without creating the directory."""
    target = tmp_path / "unused"
    backend = FileBackend(config=FileConfig(path=target))
    assert await backend.send_messages([]) == 0
    assert not target.exists()


async def test_file_backend_fail_silently_on_bad_directory(tmp_path: Path, caplog: pytest.LogCaptureFixture) -> None:
    """Test directory creation errors log and honor fail_silently."""
    blocker = tmp_path / "blocker"
    blocker.write_text("not a directory", encoding="utf-8")
    bad_path = blocker / "subdir"
    message = EmailMessage(subject="Fail", body="secret-file-body", to=["u@example.com"])

    with pytest.raises(EmailDeliveryError, match="Failed to prepare"):
        await FileBackend(config=FileConfig(path=bad_path), fail_silently=False).send_messages([message])

    with caplog.at_level(logging.WARNING, logger="litestar_email.backends.file"):
        count = await FileBackend(config=FileConfig(path=bad_path), fail_silently=True).send_messages([message])
    assert count == 0
    assert len(caplog.records) == 1
    assert caplog.records[0].exc_info is not None
    assert "secret-file-body" not in caplog.text


async def test_file_backend_default_config(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """Test default FileBackend uses ./emails and eml format."""
    monkeypatch.chdir(tmp_path)
    backend = FileBackend()
    assert backend._config.path == "./emails"
    assert backend._config.format == "eml"


async def test_file_backend_per_message_write_failure(tmp_path: Path, caplog: pytest.LogCaptureFixture) -> None:
    """Test per-message write failure raises EmailDeliveryError unless fail_silently=True, logging warnings."""

    class BoomBackend(FileBackend):
        __slots__ = ()

        async def _write_message(self, message: EmailMessage) -> None:
            msg = "simulated disk error"
            raise OSError(msg)

    message = EmailMessage(subject="Boom", body="secret-write-body", to=["u@example.com"])
    with pytest.raises(EmailDeliveryError, match="Failed to write"):
        await BoomBackend(config=FileConfig(path=tmp_path)).send_messages([message])

    with caplog.at_level(logging.WARNING, logger="litestar_email.backends.file"):
        assert await BoomBackend(config=FileConfig(path=tmp_path), fail_silently=True).send_messages([message]) == 0
    assert len(caplog.records) == 1
    assert caplog.records[0].exc_info is not None
    assert "secret-write-body" not in caplog.text
