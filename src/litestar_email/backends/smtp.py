"""Async SMTP email backend using aiosmtplib."""

import base64
import logging
from typing import TYPE_CHECKING, Any

from litestar_email.backends.base import BaseEmailBackend
from litestar_email.exceptions import EmailAuthenticationError, EmailConnectionError, EmailDeliveryError
from litestar_email.utils.module_loader import ensure_aiosmtplib

if TYPE_CHECKING:
    from collections.abc import Awaitable, Callable

    import aiosmtplib

    from litestar_email.config import SMTPConfig
    from litestar_email.message import EmailMessage

__all__ = ("SMTPBackend",)

logger = logging.getLogger(__name__)

_SMTP_AUTH_SUCCESS = 235


class SMTPBackend(BaseEmailBackend):
    """Async SMTP email backend using ``aiosmtplib``.

    Supports connection pooling via the async context manager protocol,
    STARTTLS (``use_tls=True``), implicit SSL (``use_ssl=True``), password
    login, SASL ``XOAUTH2`` via ``SMTPConfig.oauth2_token_provider``, and
    custom EHLO hostnames via ``SMTPConfig.local_hostname``.

    Example::

        config = EmailConfig(
            backend=SMTPConfig(
                host="smtp.example.com", port=587, use_tls=True
            ),
            from_email="noreply@example.com",
        )
    """

    __slots__ = ("_config", "_connection")

    def __init__(
        self,
        config: "SMTPConfig | None" = None,
        fail_silently: bool = False,
        default_from_email: str | None = None,
        default_from_name: str | None = None,
    ) -> None:
        """Initialize the SMTP backend.

        Args:
            config: SMTP configuration settings. Defaults to :class:`SMTPConfig`.
            fail_silently: If ``True``, suppress transient delivery exceptions.
            default_from_email: Default sender email when ``message.from_email`` is absent.
            default_from_name: Default sender name when ``message.from_email`` omits one.
        """
        ensure_aiosmtplib()
        super().__init__(
            fail_silently=fail_silently, default_from_email=default_from_email, default_from_name=default_from_name
        )
        if config is None:
            from litestar_email.config import SMTPConfig

            config = SMTPConfig()

        self._config = config
        self._connection: "aiosmtplib.SMTP | None" = None

    async def open(self) -> bool:
        """Open and optionally authenticate an SMTP connection.

        In ``aiosmtplib``, ``use_tls`` denotes implicit SSL on connect while
        ``start_tls=False`` disables automatic STARTTLS so upgrade timing is
        controlled explicitly via ``starttls()``. Any connection opened prior
        to a failed STARTTLS or authentication step is closed before clearing
        ``self._connection``.

        Returns:
            ``True`` if a new connection was opened, ``False`` when reusing an
            existing connection or when suppressed by ``fail_silently``.

        Raises:
            EmailConnectionError: If TCP/TLS connection fails and ``fail_silently`` is ``False``.
            EmailAuthenticationError: If password or XOAUTH2 authentication fails, regardless of ``fail_silently``.
        """
        if self._connection is not None:
            return False

        import aiosmtplib

        smtp_kwargs: dict[str, Any] = {
            "hostname": self._config.host,
            "port": self._config.port,
            "timeout": self._config.timeout,
            "use_tls": self._config.use_ssl,
            "start_tls": False,
            "validate_certs": self._config.validate_certs,
        }
        if self._config.local_hostname is not None:
            smtp_kwargs["local_hostname"] = self._config.local_hostname

        connection = aiosmtplib.SMTP(**smtp_kwargs)

        try:
            await self._connect_and_authenticate(connection, aiosmtplib)
        except aiosmtplib.SMTPConnectError as exc:
            self._abort_connection(connection)
            msg = f"Failed to connect to SMTP server {self._config.host}:{self._config.port}"
            if not self.fail_silently:
                raise EmailConnectionError(msg) from exc
            logger.warning(
                "Failed to connect to SMTP server %s:%s", self._config.host, self._config.port, exc_info=True
            )
            return False
        except EmailAuthenticationError:
            self._abort_connection(connection)
            raise
        except Exception as exc:
            self._abort_connection(connection)
            msg = f"SMTP connection error: {exc}"
            if not self.fail_silently:
                raise EmailConnectionError(msg) from exc
            logger.warning("SMTP connection error for %s:%s", self._config.host, self._config.port, exc_info=True)
            return False

        self._connection = connection
        return True

    async def close(self) -> None:
        """Close the active SMTP connection."""
        if self._connection is not None:
            try:
                await self._connection.quit()
            except Exception:
                if not self.fail_silently:
                    raise
                logger.debug("Failed to close SMTP connection", exc_info=True)
            finally:
                self._connection = None

    async def send_messages(self, messages: list["EmailMessage"]) -> int:
        """Send messages via SMTP, opening a temporary connection if needed.

        Args:
            messages: List of messages to send.

        Returns:
            Number of messages successfully sent.

        Raises:
            EmailAuthenticationError: If authentication fails, regardless of ``fail_silently``.
            EmailDeliveryError: If sending fails and ``fail_silently`` is ``False``.
        """
        if not messages:
            return 0

        new_connection = await self.open()
        if self._connection is None:
            return 0

        try:
            num_sent = 0
            for message in messages:
                try:
                    await self._send_message(message)
                    num_sent += 1
                except EmailAuthenticationError:
                    raise
                except Exception as exc:
                    if not self.fail_silently:
                        msg = f"Failed to send email to {message.to}"
                        raise EmailDeliveryError(msg) from exc
                    logger.warning("Suppressed SMTP delivery error", exc_info=True)
            return num_sent
        finally:
            if new_connection:
                await self.close()

    async def _connect_and_authenticate(self, connection: "aiosmtplib.SMTP", aiosmtplib_mod: Any) -> None:
        """Connect, optionally upgrade via STARTTLS, and authenticate an SMTP socket."""
        await connection.connect()

        if self._config.use_tls and not self._config.use_ssl:
            await connection.starttls()

        if self._config.oauth2_token_provider is not None:
            await self._authenticate_xoauth2(connection, self._config.oauth2_token_provider)
        elif self._config.username and self._config.password:
            try:
                await connection.login(self._config.username, self._config.password)
            except aiosmtplib_mod.SMTPAuthenticationError as exc:
                msg = f"SMTP authentication failed for {self._config.username}"
                raise EmailAuthenticationError(msg) from exc

    async def _send_message(self, message: "EmailMessage") -> None:
        """Send a single message over the active SMTP connection."""
        if self._connection is None:
            msg = "SMTP connection not established"
            raise RuntimeError(msg)

        email_msg = self._build_mime_message(message, include_bcc=True)
        await self._connection.send_message(email_msg)

    async def _authenticate_xoauth2(
        self, connection: "aiosmtplib.SMTP", provider: "Callable[[], str | Awaitable[str]]"
    ) -> None:
        """Authenticate using SASL ``XOAUTH2`` with ``provider``."""
        if not self._config.username:
            msg = "SMTP XOAUTH2 authentication requires username to be set"
            raise EmailAuthenticationError(msg)
        token = await self._resolve_token_provider(provider)
        if not token:
            msg = f"SMTP XOAUTH2 token provider returned an empty token for {self._config.username}"
            raise EmailAuthenticationError(msg)
        auth_bytes = f"user={self._config.username}\x01auth=Bearer {token}\x01\x01".encode()
        encoded = base64.b64encode(auth_bytes)
        response = await connection.execute_command(b"AUTH", b"XOAUTH2", encoded)
        code = response.code if hasattr(response, "code") else response[0]
        detail = response.message if hasattr(response, "message") else response[1]
        if code != _SMTP_AUTH_SUCCESS:
            msg = f"SMTP XOAUTH2 authentication failed for {self._config.username} ({code}): {detail}"
            raise EmailAuthenticationError(msg)

    @staticmethod
    def _abort_connection(connection: "aiosmtplib.SMTP") -> None:
        """Best-effort close of a half-open SMTP transport."""
        try:
            connection.close()
        except Exception:
            logger.debug("Failed to abort half-open SMTP connection", exc_info=True)
