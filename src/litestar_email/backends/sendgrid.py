"""SendGrid email backend using the SendGrid v3 HTTP API."""

import base64
from typing import TYPE_CHECKING, Any, ClassVar

from litestar_email.backends.base import _HTTPAPIBackend

if TYPE_CHECKING:
    from litestar_email.config import SendGridConfig
    from litestar_email.message import EmailMessage
    from litestar_email.transports.base import HTTPTransport

__all__ = ("SendGridBackend",)

SENDGRID_API_URL = "https://api.sendgrid.com/v3/mail/send"


class SendGridBackend(_HTTPAPIBackend):
    """Email backend delivering messages through the SendGrid v3 HTTP API.

    Example::

        config = EmailConfig(
            backend=SendGridConfig(api_key="SG.xxx..."),
            from_email="noreply@example.com",
        )
    """

    __slots__ = ("_config",)

    _provider_name: ClassVar[str] = "SendGrid"

    def __init__(
        self,
        config: "SendGridConfig | None" = None,
        fail_silently: bool = False,
        default_from_email: str | None = None,
        default_from_name: str | None = None,
    ) -> None:
        """Initialize the SendGrid backend.

        Args:
            config: SendGrid configuration settings. Defaults to :class:`SendGridConfig`.
            fail_silently: If ``True``, suppress transient delivery exceptions.
            default_from_email: Default sender email when ``message.from_email`` is absent.
            default_from_name: Default sender name when ``message.from_email`` omits one.
        """
        if config is None:
            from litestar_email.config import SendGridConfig

            config = SendGridConfig()

        super().__init__(
            http_transport=config.http_transport,
            fail_silently=fail_silently,
            default_from_email=default_from_email,
            default_from_name=default_from_name,
        )
        self._config = config

    def _transport_open_args(self) -> tuple["str | type[HTTPTransport]", dict[str, Any]]:
        """Return HTTP transport configuration for SendGrid."""
        return (
            self._config.http_transport,
            {
                "headers": {"Authorization": f"Bearer {self._config.api_key}", "Content-Type": "application/json"},
                "timeout": float(self._config.timeout),
            },
        )

    async def _send_message(self, message: "EmailMessage") -> None:
        """Send a single message via the SendGrid v3 JSON API."""
        transport = self._require_transport()
        personalization: dict[str, Any] = {"to": [{"email": email_addr} for email_addr in message.to]}
        if message.cc:
            personalization["cc"] = [{"email": email_addr} for email_addr in message.cc]
        if message.bcc:
            personalization["bcc"] = [{"email": email_addr} for email_addr in message.bcc]

        from_email, from_name, _ = self._resolve_from(message)
        from_payload: dict[str, str] = {"email": from_email}
        if from_name:
            from_payload["name"] = from_name

        payload: dict[str, Any] = {
            "personalizations": [personalization],
            "subject": message.subject,
            "from": from_payload,
        }

        content: list[dict[str, str]] = []
        if message.body:
            content.append({"type": "text/plain", "value": message.body})
        html_body = self._get_html_alternative(message)
        if html_body is not None:
            content.append({"type": "text/html", "value": html_body})
        if content:
            payload["content"] = content

        if len(message.reply_to) == 1:
            payload["reply_to"] = {"email": message.reply_to[0]}
        elif len(message.reply_to) > 1:
            payload["reply_to_list"] = [{"email": addr} for addr in message.reply_to]

        if message.headers:
            payload["headers"] = message.headers

        if message.attachments:
            payload["attachments"] = [
                {"filename": filename, "content": base64.b64encode(attach_content).decode("ascii"), "type": mimetype}
                for filename, attach_content, mimetype in message.attachments
            ]

        url = f"{self._config.api_url.rstrip('/')}/v3/mail/send" if self._config.api_url else SENDGRID_API_URL
        response = await transport.post(url, json=payload)
        await self._raise_for_status(response)
