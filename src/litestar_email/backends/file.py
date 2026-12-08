"""File email backend writing each outgoing message to disk."""

import re
from datetime import UTC, datetime
from email.generator import BytesGenerator
from email.policy import SMTP as SMTP_POLICY
from functools import partial
from io import BytesIO, StringIO
from itertools import count
from pathlib import Path
from typing import TYPE_CHECKING

import anyio

from litestar_email.backends.base import BaseEmailBackend
from litestar_email.backends.console import render_text_message
from litestar_email.exceptions import EmailDeliveryError

if TYPE_CHECKING:
    from litestar_email.config import FileConfig
    from litestar_email.message import EmailMessage

__all__ = ("FileBackend",)

_SLUG_PATTERN = re.compile(r"[^a-z0-9]+")
_SLUG_MAX_LENGTH = 50
_SLUG_FALLBACK = "no-subject"


class FileBackend(BaseEmailBackend):
    """Email backend that persists each message to its own file under ``FileConfig.path``.

    Defaults to RFC 5322 ``.eml`` files that open directly in mail clients.
    Setting ``format="text"`` produces ``.txt`` dumps identical to
    :class:`~litestar_email.backends.console.ConsoleBackend`. Exclusive file
    creation (``"xb"``) prevents concurrent writers from overwriting one
    another.
    """

    __slots__ = ("_config", "_counter")

    def __init__(
        self,
        config: "FileConfig | None" = None,
        fail_silently: bool = False,
        default_from_email: str | None = None,
        default_from_name: str | None = None,
    ) -> None:
        """Initialize the file backend.

        Args:
            config: File backend settings. Defaults to ``FileConfig(path="./emails")``.
            fail_silently: If ``True``, suppress filesystem write exceptions.
            default_from_email: Default sender email when ``message.from_email`` is absent.
            default_from_name: Default sender name when ``message.from_email`` omits one.
        """
        super().__init__(
            fail_silently=fail_silently, default_from_email=default_from_email, default_from_name=default_from_name
        )
        if config is None:
            from litestar_email.config import FileConfig

            config = FileConfig()

        self._config = config
        self._counter = count(0)

    async def open(self) -> bool:
        """Create the output directory if it does not already exist."""
        mkdir_call = partial(Path(self._config.path).mkdir, parents=True, exist_ok=True)
        await anyio.to_thread.run_sync(mkdir_call)
        return True

    async def send_messages(self, messages: list["EmailMessage"]) -> int:
        """Write outgoing messages to individual files on disk.

        Args:
            messages: List of messages to write.

        Returns:
            Number of messages successfully written.

        Raises:
            EmailDeliveryError: If directory creation or file write fails and
                ``fail_silently`` is ``False``.
        """
        if not messages:
            return 0

        try:
            await self.open()
        except Exception as exc:
            if not self.fail_silently:
                msg = f"Failed to prepare file backend directory {self._config.path!r}"
                raise EmailDeliveryError(msg) from exc
            return 0

        num_sent = 0
        for message in messages:
            try:
                await self._write_message(message)
                num_sent += 1
            except Exception as exc:
                if not self.fail_silently:
                    msg = f"Failed to write email to {self._config.path!r}"
                    raise EmailDeliveryError(msg) from exc
        return num_sent

    async def _write_message(self, message: "EmailMessage") -> None:
        """Serialize and atomically write a single message without overwriting existing files."""
        if self._config.format == "eml":
            payload = self._build_eml_bytes(message)
        else:
            buffer = StringIO()
            _, _, from_formatted = self._resolve_from(message)
            render_text_message(message, from_formatted=from_formatted, stream=buffer)
            payload = buffer.getvalue().encode("utf-8")

        base_dir = Path(self._config.path)
        while True:
            target = base_dir / self._build_filename(message)
            try:
                await anyio.to_thread.run_sync(self._write_bytes_exclusive, target, payload)
            except FileExistsError:
                continue
            else:
                return

    def _build_filename(self, message: "EmailMessage") -> str:
        """Build a UTC timestamped, monotonically numbered filename."""
        timestamp = datetime.now(UTC).strftime("%Y%m%d-%H%M%S")
        counter = f"{next(self._counter):06d}"
        slug = self._slugify(message.subject)
        extension = "eml" if self._config.format == "eml" else "txt"
        return f"{timestamp}-{counter}-{slug}.{extension}"

    def _build_eml_bytes(self, message: "EmailMessage") -> bytes:
        """Serialize ``message`` to RFC 5322 bytes using ``email.policy.SMTP``."""
        mime_msg = self._build_mime_message(message, include_bcc=True)
        buffer = BytesIO()
        BytesGenerator(buffer, policy=SMTP_POLICY).flatten(mime_msg)
        return buffer.getvalue()

    @staticmethod
    def _slugify(subject: str) -> str:
        """Convert an email subject into a safe filename slug."""
        slug = _SLUG_PATTERN.sub("-", subject.lower()).strip("-")
        if not slug:
            return _SLUG_FALLBACK
        return slug[:_SLUG_MAX_LENGTH].rstrip("-") or _SLUG_FALLBACK

    @staticmethod
    def _write_bytes_exclusive(target: Path, payload: bytes) -> None:
        """Write ``payload`` to ``target`` using exclusive creation mode."""
        with target.open("xb") as file:
            file.write(payload)
