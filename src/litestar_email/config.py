"""Configuration dataclasses and managed service provider for litestar-email."""

from collections.abc import AsyncIterator, Awaitable, Callable
from dataclasses import dataclass
from pathlib import Path
from typing import TYPE_CHECKING, Any, Literal

from litestar_email.service import EmailService

if TYPE_CHECKING:
    from litestar.datastructures import State

    from litestar_email.backends.base import BaseEmailBackend
    from litestar_email.transports.base import HTTPTransport

__all__ = (
    "AsyncServiceProvider",
    "BackendConfig",
    "EmailConfig",
    "FileConfig",
    "GmailConfig",
    "MailgunConfig",
    "ResendConfig",
    "SESConfig",
    "SMTPConfig",
    "SendGridConfig",
    "TokenProvider",
)

TokenProvider = Callable[[], str | Awaitable[str]]
"""Callable returning an OAuth2 bearer token synchronously or asynchronously."""

_VALID_FILE_FORMATS = frozenset({"eml", "text"})


class AsyncServiceProvider:
    """Provide :class:`EmailService` as an async context manager and iterator.

    Example::

        async with config.provide_service() as mailer:
            await mailer.send_message(message)
    """

    __slots__ = ("_config", "_service")

    def __init__(self, config: "EmailConfig") -> None:
        """Initialize the service provider.

        Args:
            config: The email configuration.
        """
        self._config = config
        self._service: EmailService | None = None

    async def __aenter__(self) -> EmailService:
        """Enter the async context and return a managed :class:`EmailService`."""
        self._service = EmailService(self._config)
        await self._service.__aenter__()
        return self._service

    async def __aexit__(
        self, exc_type: type[BaseException] | None, exc_val: BaseException | None, exc_tb: object
    ) -> None:
        """Exit the async context and close any opened backend connection."""
        if self._service is not None:
            try:
                await self._service.__aexit__(exc_type, exc_val, exc_tb)
            finally:
                self._service = None

    async def __aiter__(self) -> AsyncIterator[EmailService]:
        """Yield a single managed :class:`EmailService`."""
        service = await self.__aenter__()
        try:
            yield service
        finally:
            await self.__aexit__(None, None, None)


@dataclass(slots=True)
class SMTPConfig:
    """Configuration for the async SMTP email backend.

    Supports plain SMTP, STARTTLS (``use_tls=True`` on port 587), implicit SSL
    (``use_ssl=True`` on port 465), password auth, and SASL ``XOAUTH2`` via
    ``oauth2_token_provider``. For Google Workspace SMTP Relay
    (``smtp-relay.gmail.com:587``), pass ``local_hostname`` when an explicit
    EHLO domain is required.
    """

    host: str = "localhost"
    port: int = 25
    username: str | None = None
    password: str | None = None
    use_tls: bool = False
    use_ssl: bool = False
    timeout: int = 30
    local_hostname: str | None = None
    validate_certs: bool = True
    oauth2_token_provider: TokenProvider | None = None


@dataclass(slots=True)
class FileConfig:
    """Configuration for the local file email backend.

    Writes each outgoing message to its own file under ``path``. Defaults to
    RFC 5322 ``.eml`` files; set ``format="text"`` for console-style ``.txt``
    dumps.
    """

    path: str | Path = "./emails"
    format: Literal["eml", "text"] = "eml"

    def __post_init__(self) -> None:
        """Validate that ``format`` is ``"eml"`` or ``"text"``."""
        if self.format not in _VALID_FILE_FORMATS:
            msg = f"Unsupported file format: {self.format!r}. Expected 'eml' or 'text'."
            raise ValueError(msg)


@dataclass(slots=True)
class ResendConfig:
    """Configuration for the Resend HTTP API email backend.

    Set ``api_url`` to route requests to a custom base URL (for example
    ``http://localhost:8025``) instead of ``https://api.resend.com``. ``None`` and
    ``""`` both use the live Resend API.
    """

    api_key: str = ""
    timeout: int = 30
    http_transport: "str | type[HTTPTransport]" = "httpx"
    api_url: str | None = None


@dataclass(slots=True)
class SendGridConfig:
    """Configuration for the SendGrid v3 HTTP API email backend.

    Set ``api_url`` to route requests to a custom base URL (for example
    ``http://localhost:8025``) instead of ``https://api.sendgrid.com``. ``None`` and
    ``""`` both use the live SendGrid API.
    """

    api_key: str = ""
    timeout: int = 30
    http_transport: "str | type[HTTPTransport]" = "httpx"
    api_url: str | None = None


@dataclass(slots=True)
class MailgunConfig:
    """Configuration for the Mailgun HTTP API email backend.

    Set ``api_url`` to route requests to a custom base URL (for example
    ``http://localhost:8025``), overriding ``region``. ``None`` and ``""`` both
    use the live Mailgun API for ``region``.
    """

    api_key: str = ""
    domain: str = ""
    region: str = "us"
    timeout: int = 30
    http_transport: "str | type[HTTPTransport]" = "httpx"
    api_url: str | None = None


@dataclass(slots=True)
class SESConfig:
    """Configuration for the Amazon SES API v2 email backend.

    Set ``endpoint_url`` to route requests to a custom endpoint or local AWS
    emulator instead of ``https://email.<region>.amazonaws.com``.
    """

    region: str = "us-east-1"
    aws_access_key_id: str | None = None
    aws_secret_access_key: str | None = None
    aws_session_token: str | None = None
    endpoint_url: str | None = None
    timeout: int = 30
    http_transport: "str | type[HTTPTransport]" = "httpx"


@dataclass(slots=True)
class GmailConfig:
    """Configuration for the Gmail REST API v1 email backend.

    Resolves OAuth2 bearer tokens in order: ``access_token``,
    ``token_provider``, and finally Google Application Default Credentials via
    ``google-auth`` (optional ``[google]`` extra) with optional Workspace
    domain-wide delegation via ``delegated_user``. Set ``create_draft=True`` to
    create Gmail drafts instead of sending messages directly.
    """

    access_token: str | None = None
    token_provider: TokenProvider | None = None
    user_id: str = "me"
    api_url: str = "https://gmail.googleapis.com"
    scopes: tuple[str, ...] = ("https://www.googleapis.com/auth/gmail.send",)
    delegated_user: str | None = None
    create_draft: bool = False
    timeout: int = 30
    http_transport: "str | type[HTTPTransport]" = "httpx"


BackendConfig = FileConfig | GmailConfig | MailgunConfig | ResendConfig | SESConfig | SMTPConfig | SendGridConfig
"""Type alias for all built-in backend configuration dataclasses."""


@dataclass(slots=True)
class EmailConfig:
    """Top-level configuration for :class:`~litestar_email.plugin.EmailPlugin`.

    Set ``enabled=False`` to turn delivery into a no-op returning ``0`` sent
    messages without opening any backend connection.
    """

    backend: str | BackendConfig = "console"
    from_email: str = "noreply@localhost"
    from_name: str = ""
    fail_silently: bool = False
    enabled: bool = True
    email_service_dependency_key: str = "mailer"
    email_service_state_key: str = "mailer"

    @property
    def signature_namespace(self) -> dict[str, Any]:
        """Forward-reference symbols registered on the Litestar app."""
        from litestar_email.backends.base import BaseEmailBackend
        from litestar_email.message import EmailMessage, EmailMultiAlternatives
        from litestar_email.templates import TemplateRenderer

        return {
            "BaseEmailBackend": BaseEmailBackend,
            "EmailConfig": EmailConfig,
            "EmailMessage": EmailMessage,
            "EmailMultiAlternatives": EmailMultiAlternatives,
            "EmailService": EmailService,
            "FileConfig": FileConfig,
            "GmailConfig": GmailConfig,
            "MailgunConfig": MailgunConfig,
            "ResendConfig": ResendConfig,
            "SESConfig": SESConfig,
            "SMTPConfig": SMTPConfig,
            "SendGridConfig": SendGridConfig,
            "TemplateRenderer": TemplateRenderer,
        }

    @property
    def dependencies(self) -> dict[str, Any]:
        """Litestar dependency providers using an async generator."""
        return self.build_dependencies()

    def build_dependencies(self, *, scope: str = "handler") -> dict[str, Any]:
        """Return named Litestar dependency providers for ``scope``.

        Args:
            scope: Lifetime scope used when registering a Litestar 3 ``Provider``.

        Returns:
            Mapping from ``email_service_dependency_key`` to its provider.
        """
        from litestar_email._compat import build_service_provider

        key = self.email_service_dependency_key
        return {key: build_service_provider(self._provide_service_dependency, key=key, scope=scope)}

    def get_service(self, state: "State | None" = None) -> EmailService:
        """Return an :class:`EmailService` instance for this configuration.

        Args:
            state: Optional Litestar application state containing a cached
                service or config instance.

        Returns:
            An :class:`EmailService` instance.
        """
        if state is not None and self.email_service_state_key in state:
            cached = state[self.email_service_state_key]
            if isinstance(cached, EmailService):
                return cached
            if isinstance(cached, EmailConfig):
                return EmailService(cached)

        return EmailService(self)

    def get_backend(self, fail_silently: bool | None = None) -> "BaseEmailBackend":
        """Return an instantiated backend configured for this :class:`EmailConfig`.

        Args:
            fail_silently: Optional override for ``fail_silently`` behavior.

        Returns:
            A configured :class:`BaseEmailBackend` instance.
        """
        from litestar_email.backends import get_backend

        return get_backend(self.backend, fail_silently=fail_silently, config=self)

    def provide_service(self) -> AsyncServiceProvider:
        """Return an :class:`AsyncServiceProvider` context manager for :class:`EmailService`."""
        return AsyncServiceProvider(self)

    async def _provide_service_dependency(self) -> AsyncIterator[EmailService]:
        """Yield a handler-scoped :class:`EmailService` for Litestar DI."""
        async with self.provide_service() as mailer:
            yield mailer
