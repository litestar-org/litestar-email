"""Console email backend and shared plain-text message rendering."""

import logging
import sys
from typing import TYPE_CHECKING, TextIO

from litestar_email.backends.base import BaseEmailBackend
from litestar_email.exceptions import EmailDeliveryError

if TYPE_CHECKING:
    from litestar_email.message import EmailMessage

__all__ = ("ConsoleBackend", "render_text_message")

logger = logging.getLogger(__name__)


def render_text_message(message: "EmailMessage", *, from_formatted: str, stream: TextIO) -> None:
    """Write a console-style plain-text rendering of ``message`` to ``stream``.

    Shared by :class:`ConsoleBackend` and
    :class:`~litestar_email.backends.file.FileBackend` (``format="text"``) so
    both outputs stay byte-identical for the same message.

    Args:
        message: The email message to render.
        from_formatted: Pre-formatted RFC 5322 sender address string.
        stream: Destination text stream.
    """
    separator = "-" * 60
    stream.write(f"{separator}\n")
    stream.write(f"Subject: {message.subject}\n")
    stream.write(f"From: {from_formatted}\n")
    stream.write(f"To: {', '.join(message.to)}\n")

    if message.cc:
        stream.write(f"Cc: {', '.join(message.cc)}\n")
    if message.bcc:
        stream.write(f"Bcc: {', '.join(message.bcc)}\n")
    if message.reply_to:
        stream.write(f"Reply-To: {', '.join(message.reply_to)}\n")
    if message.headers:
        stream.writelines(f"{key}: {value}\n" for key, value in message.headers.items())

    stream.write(f"\n{message.body}\n")

    for content, mimetype in message.alternatives:
        stream.write(f"\n--- Alternative ({mimetype}) ---\n")
        stream.write(f"{content}\n")

    if message.attachments:
        stream.write("\nAttachments:\n")
        for filename, _, mimetype in message.attachments:
            stream.write(f"  - {filename} ({mimetype})\n")

    stream.write(f"{separator}\n\n")


class ConsoleBackend(BaseEmailBackend):
    """Email backend that writes messages to a text stream (default: ``sys.stdout``)."""

    __slots__ = ("stream",)

    def __init__(
        self,
        fail_silently: bool = False,
        stream: TextIO | None = None,
        default_from_email: str | None = None,
        default_from_name: str | None = None,
    ) -> None:
        """Initialize the console backend.

        Args:
            fail_silently: If ``True``, suppress stream write exceptions.
            stream: Output text stream. Defaults to ``sys.stdout``.
            default_from_email: Default sender email when ``message.from_email`` is absent.
            default_from_name: Default sender name when ``message.from_email`` omits one.
        """
        super().__init__(
            fail_silently=fail_silently, default_from_email=default_from_email, default_from_name=default_from_name
        )
        self.stream = stream or sys.stdout

    async def send_messages(self, messages: list["EmailMessage"]) -> int:
        """Write email messages to ``self.stream``.

        Args:
            messages: List of messages to output.

        Returns:
            Number of messages written.

        Raises:
            EmailDeliveryError: When writing fails and ``fail_silently`` is ``False``.
        """
        sent = 0
        for message in messages:
            try:
                self._write_message(message)
                sent += 1
            except Exception as exc:
                if not self.fail_silently:
                    msg = "Failed to write email to console stream"
                    raise EmailDeliveryError(msg) from exc
                logger.warning("Failed to write email to console stream", exc_info=True)
        return sent

    def _write_message(self, message: "EmailMessage") -> None:
        """Write and flush a single message."""
        _, _, from_formatted = self._resolve_from(message)
        render_text_message(message, from_formatted=from_formatted, stream=self.stream)
        self.stream.flush()
