"""Abstract base classes for email backends and shared HTTP API delivery."""

import inspect
import logging
import math
from abc import ABC, abstractmethod
from datetime import UTC, datetime
from email.generator import BytesGenerator
from email.message import EmailMessage as StdEmailMessage
from email.policy import SMTP as SMTP_POLICY
from email.utils import formataddr, parseaddr, parsedate_to_datetime
from io import BytesIO
from typing import TYPE_CHECKING, Any, ClassVar, Self

from litestar_email.exceptions import EmailAuthenticationError, EmailDeliveryError, EmailRateLimitError
from litestar_email.utils.module_loader import ensure_aiohttp, ensure_httpx, ensure_httpx2

if TYPE_CHECKING:
    from collections.abc import Awaitable, Callable

    from litestar_email.message import EmailMessage
    from litestar_email.transports.base import HTTPResponse, HTTPTransport

__all__ = ("BaseEmailBackend",)

logger = logging.getLogger(__name__)

_HTTP_SUCCESS_STATUSES = range(200, 300)
_HTTP_AUTH_ERROR_STATUSES = frozenset({401, 403})
_HTTP_TOO_MANY_REQUESTS = 429


class BaseEmailBackend(ABC):
    """Abstract base class for async email backends.

    Subclasses must implement :meth:`send_messages` and may override
    :meth:`open` and :meth:`close` for connection pooling.
    """

    __slots__ = ("_default_from_email", "_default_from_name", "fail_silently")

    def __init__(
        self, fail_silently: bool = False, default_from_email: str | None = None, default_from_name: str | None = None
    ) -> None:
        """Initialize the email backend.

        Args:
            fail_silently: If ``True``, suppress transient delivery exceptions.
            default_from_email: Default sender email when ``message.from_email`` is absent.
            default_from_name: Default sender display name when ``message.from_email`` omits one.
        """
        self.fail_silently = fail_silently
        self._default_from_email = default_from_email
        self._default_from_name = default_from_name

    async def open(self) -> bool:
        """Open a connection or transport session.

        Returns:
            ``True`` if a new connection was opened, ``False`` if reusing an existing one.
        """
        return True

    async def close(self) -> None:
        """Close the connection and release resources."""

    async def __aenter__(self) -> Self:
        """Enter the async context manager and open the backend."""
        await self.open()
        return self

    async def __aexit__(
        self, exc_type: type[BaseException] | None, exc_val: BaseException | None, exc_tb: object
    ) -> None:
        """Exit the async context manager and close the backend."""
        await self.close()

    @abstractmethod
    async def send_messages(self, messages: list["EmailMessage"]) -> int:
        """Send one or more email messages.

        Args:
            messages: List of :class:`~litestar_email.message.EmailMessage` objects.

        Returns:
            Number of messages successfully sent.
        """
        ...

    def _resolve_from(self, message: "EmailMessage") -> tuple[str, str, str]:
        """Resolve ``(email, name, formatted)`` for the message sender."""
        raw_from = message.from_email or self._default_from_email or ""
        name, email_addr = parseaddr(raw_from)
        if not name and self._default_from_name:
            name = self._default_from_name
        formatted = formataddr((name, email_addr)) if email_addr else ""
        return email_addr, name, formatted

    def _build_mime_message(self, message: "EmailMessage", *, include_bcc: bool = True) -> StdEmailMessage:
        """Convert an :class:`EmailMessage` into a stdlib RFC 5322 ``EmailMessage``.

        Args:
            message: Source message container.
            include_bcc: Whether to include the ``Bcc`` header in the generated
                MIME headers. Set ``False`` for raw API submissions (such as
                Amazon SES ``Raw``) where recipients are passed separately.

        Returns:
            Populated :class:`email.message.EmailMessage`.
        """
        mime_msg = StdEmailMessage()
        mime_msg["Subject"] = message.subject
        _, _, from_formatted = self._resolve_from(message)
        mime_msg["From"] = from_formatted
        mime_msg["To"] = ", ".join(message.to)

        if message.cc:
            mime_msg["Cc"] = ", ".join(message.cc)
        if include_bcc and message.bcc:
            mime_msg["Bcc"] = ", ".join(message.bcc)
        if message.reply_to:
            mime_msg["Reply-To"] = ", ".join(message.reply_to)

        for key, value in message.headers.items():
            mime_msg[key] = value

        mime_msg.set_content(message.body)

        for content, mimetype in message.alternatives:
            if mimetype == "text/html":
                mime_msg.add_alternative(content, subtype="html")
            elif mimetype.startswith("text/"):
                mime_msg.add_alternative(content, subtype=mimetype.split("/", 1)[1])

        for filename, attach_content, mimetype in message.attachments:
            if "/" in mimetype:
                maintype, subtype = mimetype.split("/", 1)
            else:
                maintype, subtype = "application", "octet-stream"
            mime_msg.add_attachment(attach_content, maintype=maintype, subtype=subtype, filename=filename)

        return mime_msg

    def _build_mime_bytes(self, message: "EmailMessage", *, include_bcc: bool = True) -> bytes:
        """Serialize ``message`` to RFC 5322 bytes using ``email.policy.SMTP``."""
        mime_msg = self._build_mime_message(message, include_bcc=include_bcc)
        buffer = BytesIO()
        BytesGenerator(buffer, policy=SMTP_POLICY).flatten(mime_msg)
        return buffer.getvalue()

    @staticmethod
    def _parse_retry_after(value: str | None) -> int | None:
        """Parse an HTTP ``Retry-After`` header in seconds or RFC 9110 HTTP-date form.

        Args:
            value: Raw ``Retry-After`` header string, or ``None``.

        Returns:
            Non-negative delay in whole seconds, or ``None`` if absent or unparsable.
        """
        if not value:
            return None
        stripped = value.strip()
        if not stripped:
            return None
        try:
            return max(0, int(stripped))
        except ValueError:
            pass
        try:
            return max(0, math.ceil(float(stripped)))
        except (ValueError, OverflowError):
            pass
        try:
            retry_at = parsedate_to_datetime(stripped)
        except (TypeError, ValueError):
            return None
        if retry_at.tzinfo is None:
            retry_at = retry_at.replace(tzinfo=UTC)
        delta = (retry_at - datetime.now(UTC)).total_seconds()
        return max(0, math.ceil(delta))

    @staticmethod
    async def _resolve_token_provider(provider: "Callable[[], str | Awaitable[str]]") -> str:
        """Invoke a synchronous or asynchronous token provider callable."""
        result = provider()
        if inspect.isawaitable(result):
            resolved = await result
            return str(resolved)
        return str(result)


class _HTTPAPIBackend(BaseEmailBackend):
    """Shared base class for HTTP API email backends.

    Handles early optional transport dependency validation, transport lifecycle
    management, batched send error propagation, and standardized HTTP status
    mapping (``429`` → :class:`EmailRateLimitError`, ``401``/``403`` →
    :class:`EmailAuthenticationError`, other ``>=400`` →
    :class:`EmailDeliveryError`).
    """

    __slots__ = ("_transport",)

    _provider_name: ClassVar[str] = "HTTP API"

    def __init__(
        self,
        *,
        http_transport: "str | type[HTTPTransport]",
        fail_silently: bool = False,
        default_from_email: str | None = None,
        default_from_name: str | None = None,
    ) -> None:
        super().__init__(
            fail_silently=fail_silently, default_from_email=default_from_email, default_from_name=default_from_name
        )
        if http_transport == "httpx":
            ensure_httpx()
        elif http_transport == "httpx2":
            ensure_httpx2()
        elif http_transport == "aiohttp":
            ensure_aiohttp()
        self._transport: "HTTPTransport | None" = None

    async def open(self) -> bool:
        """Open a configured HTTP transport session when not already open."""
        if self._transport is not None:
            return False

        from litestar_email.transports import get_transport

        transport_spec, open_kwargs = self._transport_open_args()
        transport = get_transport(transport_spec)
        await transport.open(**open_kwargs)
        self._transport = transport
        return True

    async def close(self) -> None:
        """Close the HTTP transport and reset internal state."""
        if self._transport is not None:
            try:
                await self._transport.close()
            except Exception:
                if not self.fail_silently:
                    raise
                logger.debug("Failed to close %s HTTP transport", self._provider_name, exc_info=True)
            finally:
                self._transport = None

    async def send_messages(self, messages: list["EmailMessage"]) -> int:
        """Send messages via the provider HTTP API with automatic session scoping."""
        if not messages:
            return 0

        new_connection = await self.open()
        try:
            num_sent = 0
            for message in messages:
                try:
                    await self._send_message(message)
                    num_sent += 1
                except (EmailRateLimitError, EmailAuthenticationError):
                    raise
                except EmailDeliveryError:
                    if not self.fail_silently:
                        raise
                    logger.warning("Suppressed delivery error via %s", self._provider_name, exc_info=True)
                except Exception as exc:
                    if not self.fail_silently:
                        msg = f"Failed to send email to {message.to} via {self._provider_name}"
                        raise EmailDeliveryError(msg) from exc
                    logger.warning("Suppressed unexpected send error via %s", self._provider_name, exc_info=True)
            return num_sent
        finally:
            if new_connection:
                await self.close()

    @abstractmethod
    def _transport_open_args(self) -> tuple["str | type[HTTPTransport]", dict[str, Any]]:
        """Return ``(http_transport, open_kwargs)`` used by :meth:`open`."""
        ...

    @abstractmethod
    async def _send_message(self, message: "EmailMessage") -> None:
        """Send a single message over the initialized transport."""
        ...

    def _require_transport(self) -> "HTTPTransport":
        """Return the active transport or raise ``RuntimeError`` when closed."""
        if self._transport is None:
            msg = f"{self._provider_name} transport not initialized"
            raise RuntimeError(msg)
        return self._transport

    async def _raise_for_status(self, response: "HTTPResponse") -> None:
        """Raise typed email exceptions for any response outside HTTP ``2xx``."""
        status = response.status_code
        if status == _HTTP_TOO_MANY_REQUESTS:
            retry_seconds = self._parse_retry_after(response.get_header("Retry-After"))
            msg = f"{self._provider_name} API rate limit exceeded"
            raise EmailRateLimitError(msg, retry_after=retry_seconds)
        if status in _HTTP_AUTH_ERROR_STATUSES:
            error_detail = await response.text()
            msg = f"{self._provider_name} authentication failed: {error_detail}"
            raise EmailAuthenticationError(msg)
        if status not in _HTTP_SUCCESS_STATUSES:
            error_detail = await response.text()
            msg = f"{self._provider_name} API error: {status} - {error_detail}"
            raise EmailDeliveryError(msg)

    @staticmethod
    def _get_html_alternative(message: "EmailMessage") -> str | None:
        """Return the first ``text/html`` alternative body, or ``None`` when absent."""
        return next((content for content, mimetype in message.alternatives if mimetype == "text/html"), None)
