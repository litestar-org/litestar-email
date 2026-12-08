"""Gmail REST API v1 email backend supporting OAuth2 tokens and Google ADC."""

import base64
from email.generator import BytesGenerator
from email.policy import SMTP as SMTP_POLICY
from io import BytesIO
from typing import TYPE_CHECKING, Any, ClassVar
from urllib.parse import quote

import anyio

from litestar_email.backends.base import _HTTPAPIBackend
from litestar_email.exceptions import EmailAuthenticationError
from litestar_email.utils.module_loader import ensure_google_auth

if TYPE_CHECKING:
    from litestar_email.config import GmailConfig
    from litestar_email.message import EmailMessage
    from litestar_email.transports.base import HTTPTransport

__all__ = ("GmailBackend",)


class GmailBackend(_HTTPAPIBackend):
    """Email backend delivering RFC 5322 messages through the Gmail REST API v1.

    Supports three OAuth2 authentication modes evaluated in order:

    1. Static ``GmailConfig.access_token``.
    2. Sync or async ``GmailConfig.token_provider`` callable (for per-user
       OAuth token refresh or custom credential brokers).
    3. Google Application Default Credentials via ``google-auth`` (install the
       optional ``[google]`` extra), with optional Google Workspace domain-wide
       delegation via ``GmailConfig.delegated_user``.

    Set ``GmailConfig.create_draft=True`` to create Gmail drafts instead of
    sending immediately.
    """

    __slots__ = ("_config",)

    _provider_name: ClassVar[str] = "Gmail"

    def __init__(
        self,
        config: "GmailConfig | None" = None,
        fail_silently: bool = False,
        default_from_email: str | None = None,
        default_from_name: str | None = None,
    ) -> None:
        """Initialize the Gmail API backend.

        Args:
            config: Gmail configuration settings. Defaults to :class:`GmailConfig`.
            fail_silently: If ``True``, suppress transient delivery exceptions.
            default_from_email: Default sender email when ``message.from_email`` is absent.
            default_from_name: Default sender name when ``message.from_email`` omits one.
        """
        if config is None:
            from litestar_email.config import GmailConfig

            config = GmailConfig()

        if config.access_token is None and config.token_provider is None:
            ensure_google_auth()

        super().__init__(
            http_transport=config.http_transport,
            fail_silently=fail_silently,
            default_from_email=default_from_email,
            default_from_name=default_from_name,
        )
        self._config = config

    def _transport_open_args(self) -> tuple["str | type[HTTPTransport]", dict[str, Any]]:
        """Return HTTP transport configuration for the Gmail API."""
        return (
            self._config.http_transport,
            {"headers": {"Content-Type": "application/json"}, "timeout": float(self._config.timeout)},
        )

    async def _send_message(self, message: "EmailMessage") -> None:
        """Serialize ``message`` to base64url RFC 5322 MIME and POST to Gmail API."""
        transport = self._require_transport()
        token = await self._resolve_access_token()

        mime_msg = self._build_mime_message(message, include_bcc=True)
        buffer = BytesIO()
        BytesGenerator(buffer, policy=SMTP_POLICY).flatten(mime_msg)
        raw_encoded = base64.urlsafe_b64encode(buffer.getvalue()).decode("ascii")

        base_url = self._config.api_url.rstrip("/")
        user_segment = quote(self._config.user_id, safe="")
        if self._config.create_draft:
            url = f"{base_url}/gmail/v1/users/{user_segment}/drafts"
            payload: dict[str, Any] = {"message": {"raw": raw_encoded}}
        else:
            url = f"{base_url}/gmail/v1/users/{user_segment}/messages/send"
            payload = {"raw": raw_encoded}

        response = await transport.post(url, json=payload, headers={"Authorization": f"Bearer {token}"})
        await self._raise_for_status(response)

    async def _resolve_access_token(self) -> str:
        """Obtain an OAuth2 bearer token using the configured credential source."""
        if self._config.access_token:
            return self._config.access_token

        if self._config.token_provider is not None:
            token = await self._resolve_token_provider(self._config.token_provider)
            if not token:
                msg = "Gmail token_provider returned an empty access token"
                raise EmailAuthenticationError(msg)
            return token

        return await anyio.to_thread.run_sync(self._fetch_adc_token)

    def _fetch_adc_token(self) -> str:
        """Load and refresh Google Application Default Credentials."""
        ensure_google_auth()
        import google.auth
        from google.auth.transport.requests import Request

        credentials: Any
        try:
            credentials, _ = google.auth.default(scopes=list(self._config.scopes))
            if self._config.delegated_user and hasattr(credentials, "with_subject"):
                credentials = credentials.with_subject(self._config.delegated_user)
            if not credentials.valid or not credentials.token:
                credentials.refresh(Request())
        except Exception as exc:
            msg = f"Gmail ADC credential resolution failed: {exc}"
            raise EmailAuthenticationError(msg) from exc

        token = getattr(credentials, "token", None)
        if not token:
            msg = "Gmail ADC credentials produced an empty access token"
            raise EmailAuthenticationError(msg)
        return str(token)
