"""Resend email backend using the Resend HTTP API."""

import base64
from typing import TYPE_CHECKING, Any, ClassVar

from litestar_email.backends.base import _HTTPAPIBackend

if TYPE_CHECKING:
    from litestar_email.config import ResendConfig
    from litestar_email.message import EmailMessage
    from litestar_email.transports.base import HTTPTransport

__all__ = ("ResendBackend",)

RESEND_API_URL = "https://api.resend.com/emails"


class ResendBackend(_HTTPAPIBackend):
    """Email backend delivering messages through the Resend HTTP API.

    Example::

        config = EmailConfig(
            backend=ResendConfig(api_key="re_xxx..."),
            from_email="noreply@example.com",
        )
    """

    __slots__ = ("_config",)

    _provider_name: ClassVar[str] = "Resend"

    def __init__(
        self,
        config: "ResendConfig | None" = None,
        fail_silently: bool = False,
        default_from_email: str | None = None,
        default_from_name: str | None = None,
    ) -> None:
        """Initialize the Resend backend.

        Args:
            config: Resend configuration settings. Defaults to :class:`ResendConfig`.
            fail_silently: If ``True``, suppress transient delivery exceptions.
            default_from_email: Default sender email when ``message.from_email`` is absent.
            default_from_name: Default sender name when ``message.from_email`` omits one.
        """
        if config is None:
            from litestar_email.config import ResendConfig

            config = ResendConfig()

        super().__init__(
            http_transport=config.http_transport,
            fail_silently=fail_silently,
            default_from_email=default_from_email,
            default_from_name=default_from_name,
        )
        self._config = config

    def _transport_open_args(self) -> tuple["str | type[HTTPTransport]", dict[str, Any]]:
        """Return HTTP transport configuration for Resend."""
        return (
            self._config.http_transport,
            {
                "headers": {"Authorization": f"Bearer {self._config.api_key}", "Content-Type": "application/json"},
                "timeout": float(self._config.timeout),
            },
        )

    async def _send_message(self, message: "EmailMessage") -> None:
        """Send a single message via the Resend JSON API."""
        transport = self._require_transport()
        _, _, from_formatted = self._resolve_from(message)
        payload: dict[str, Any] = {"from": from_formatted, "to": message.to, "subject": message.subject}

        if message.body:
            payload["text"] = message.body

        html_body = self._get_html_alternative(message)
        if html_body is not None:
            payload["html"] = html_body

        if message.cc:
            payload["cc"] = message.cc
        if message.bcc:
            payload["bcc"] = message.bcc
        if message.reply_to:
            payload["reply_to"] = message.reply_to[0] if len(message.reply_to) == 1 else message.reply_to
        if message.headers:
            payload["headers"] = message.headers
        if message.attachments:
            attachments_payload: list[dict[str, str]] = []
            for filename, attach_content, mimetype in message.attachments:
                entry = {"filename": filename, "content": base64.b64encode(attach_content).decode("ascii")}
                if mimetype:
                    entry["content_type"] = mimetype
                attachments_payload.append(entry)
            payload["attachments"] = attachments_payload

        url = f"{self._config.api_url.rstrip('/')}/emails" if self._config.api_url else RESEND_API_URL
        response = await transport.post(url, json=payload)
        await self._raise_for_status(response)
