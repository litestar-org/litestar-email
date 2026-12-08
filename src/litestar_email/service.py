"""High-level email sending service with lazy connection reuse."""

from typing import TYPE_CHECKING, Self

from litestar_email.backends import BaseEmailBackend

if TYPE_CHECKING:
    from litestar_email.config import EmailConfig
    from litestar_email.message import EmailMessage

__all__ = ("EmailService",)


class EmailService:
    """High-level helper for sending email with a configured backend.

    Inside an ``async with`` block (including Litestar's per-request DI), the
    backend connection is opened lazily on the first non-empty send, reused
    across subsequent sends in that block, and closed on exit. Outside a
    context manager, each call opens and closes a fresh backend instance.
    """

    __slots__ = ("_backend", "_config", "_in_context")

    def __init__(self, config: "EmailConfig") -> None:
        """Initialize the email service.

        Args:
            config: The email configuration.
        """
        self._config = config
        self._backend: BaseEmailBackend | None = None
        self._in_context = False

    @property
    def config(self) -> "EmailConfig":
        """Active :class:`~litestar_email.config.EmailConfig`."""
        return self._config

    def get_backend(self) -> BaseEmailBackend:
        """Return the cached backend when open in context, otherwise a new instance."""
        if self._backend is not None:
            return self._backend
        return self._config.get_backend()

    async def send_messages(self, messages: list["EmailMessage"]) -> int:
        """Send a list of email messages.

        Args:
            messages: List of :class:`~litestar_email.message.EmailMessage` objects.

        Returns:
            Number of messages accepted by the backend. Returns ``0`` when
            ``config.enabled`` is ``False`` or ``messages`` is empty.
        """
        if not self._config.enabled or not messages:
            return 0

        if self._in_context or self._backend is not None:
            if self._backend is None:
                backend = self._config.get_backend()
                await backend.open()
                self._backend = backend
            return await self._backend.send_messages(messages)

        backend = self._config.get_backend()
        try:
            await backend.open()
            return await backend.send_messages(messages)
        finally:
            await backend.close()

    async def send_message(self, message: "EmailMessage") -> int:
        """Send a single email message.

        Args:
            message: The email message to send.

        Returns:
            Number of messages sent (``0`` or ``1``).
        """
        return await self.send_messages([message])

    async def __aenter__(self) -> Self:
        """Mark the service as managed so the first send opens and reuses one backend."""
        self._in_context = True
        return self

    async def __aexit__(
        self, exc_type: type[BaseException] | None, exc_val: BaseException | None, exc_tb: object
    ) -> None:
        """Exit managed context and close the backend if one was opened."""
        self._in_context = False
        if self._backend is not None:
            try:
                await self._backend.close()
            finally:
                self._backend = None
