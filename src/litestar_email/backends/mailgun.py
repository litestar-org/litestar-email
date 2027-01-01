"""Mailgun email backend using the Mailgun HTTP API."""

from typing import TYPE_CHECKING, Any, ClassVar

from litestar_email.backends.base import _HTTPAPIBackend

if TYPE_CHECKING:
    from litestar_email.config import MailgunConfig
    from litestar_email.message import EmailMessage
    from litestar_email.transports.base import HTTPTransport

__all__ = ("MailgunBackend",)

MAILGUN_US_URL = "https://api.mailgun.net"
MAILGUN_EU_URL = "https://api.eu.mailgun.net"


class MailgunBackend(_HTTPAPIBackend):
    """Email backend delivering messages through the Mailgun HTTP API.

    Supports both US and EU regional endpoints (``region="us"`` or ``"eu"``).

    Example::

        config = EmailConfig(
            backend=MailgunConfig(
                api_key="key-xxx...", domain="mg.example.com"
            ),
            from_email="noreply@example.com",
        )
    """

    __slots__ = ("_config",)

    _provider_name: ClassVar[str] = "Mailgun"

    def __init__(
        self,
        config: "MailgunConfig | None" = None,
        fail_silently: bool = False,
        default_from_email: str | None = None,
        default_from_name: str | None = None,
    ) -> None:
        """Initialize the Mailgun backend.

        Args:
            config: Mailgun configuration settings. Defaults to :class:`MailgunConfig`.
            fail_silently: If ``True``, suppress transient delivery exceptions.
            default_from_email: Default sender email when ``message.from_email`` is absent.
            default_from_name: Default sender name when ``message.from_email`` omits one.
        """
        if config is None:
            from litestar_email.config import MailgunConfig

            config = MailgunConfig()

        super().__init__(
            http_transport=config.http_transport,
            fail_silently=fail_silently,
            default_from_email=default_from_email,
            default_from_name=default_from_name,
        )
        self._config = config

    def _transport_open_args(self) -> tuple["str | type[HTTPTransport]", dict[str, Any]]:
        """Return HTTP transport configuration for Mailgun."""
        return (
            self._config.http_transport,
            {"auth": ("api", self._config.api_key), "timeout": float(self._config.timeout)},
        )

    async def _send_message(self, message: "EmailMessage") -> None:
        """Send a single message via Mailgun multipart form-data API."""
        transport = self._require_transport()
        _, _, from_formatted = self._resolve_from(message)
        data: dict[str, Any] = {"from": from_formatted, "to": ",".join(message.to), "subject": message.subject}

        if message.body:
            data["text"] = message.body

        html_body = self._get_html_alternative(message)
        if html_body is not None:
            data["html"] = html_body

        if message.cc:
            data["cc"] = ",".join(message.cc)
        if message.bcc:
            data["bcc"] = ",".join(message.bcc)
        if message.reply_to:
            data["h:Reply-To"] = ", ".join(message.reply_to)
        if message.headers:
            for key, value in message.headers.items():
                data[f"h:{key}"] = value

        files: list[tuple[str, tuple[str, bytes, str]]] | None = None
        if message.attachments:
            files = [
                ("attachment", (filename, content, self._validate_mimetype(mimetype)))
                for filename, content, mimetype in message.attachments
            ]

        if self._config.api_url:
            base_url = self._config.api_url.rstrip("/")
        else:
            base_url = MAILGUN_EU_URL if self._config.region == "eu" else MAILGUN_US_URL
        response = await transport.post(f"{base_url}/v3/{self._config.domain}/messages", data=data, files=files)
        await self._raise_for_status(response)

    @staticmethod
    def _validate_mimetype(mimetype: str) -> str:
        """Return ``mimetype`` unchanged, rejecting characters that are invalid in a multipart header."""
        if not mimetype.isprintable():
            msg = f"Invalid control character in attachment MIME type: {mimetype!r}"
            raise ValueError(msg)
        return mimetype
