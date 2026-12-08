"""Amazon SES email backend using the SES API v2 with SigV4 signing."""

import base64
from email.generator import BytesGenerator
from email.policy import SMTP as SMTP_POLICY
from io import BytesIO
from typing import TYPE_CHECKING, Any, ClassVar

import msgspec

from litestar_email.backends.base import _HTTPAPIBackend
from litestar_email.exceptions import EmailAuthenticationError, EmailDeliveryError
from litestar_email.utils.module_loader import ensure_botocore

if TYPE_CHECKING:
    from litestar_email.config import SESConfig
    from litestar_email.message import EmailMessage
    from litestar_email.transports.base import HTTPTransport

__all__ = ("SESBackend",)


class SESBackend(_HTTPAPIBackend):
    """Amazon SES email backend using the SES API v2.

    Uses ``botocore`` for AWS Signature Version 4 (SigV4) signing. Request
    payloads are encoded once via ``msgspec.json.encode`` and passed verbatim
    as raw bytes so transport serialization cannot diverge from the signed body.
    Messages carrying attachments or custom headers are automatically serialized
    as RFC 5322 MIME under ``Content.Raw``; simpler messages use ``Content.Simple``.

    Example::

        config = EmailConfig(
            backend=SESConfig(region="us-east-1"),
            from_email="noreply@example.com",
        )
    """

    __slots__ = ("_config",)

    _provider_name: ClassVar[str] = "Amazon SES"

    def __init__(
        self,
        config: "SESConfig | None" = None,
        fail_silently: bool = False,
        default_from_email: str | None = None,
        default_from_name: str | None = None,
    ) -> None:
        """Initialize the Amazon SES backend.

        Args:
            config: SES configuration settings. Defaults to :class:`SESConfig`.
            fail_silently: If ``True``, suppress transient delivery exceptions.
            default_from_email: Default sender email when ``message.from_email`` is absent.
            default_from_name: Default sender name when ``message.from_email`` omits one.
        """
        ensure_botocore()
        if config is None:
            from litestar_email.config import SESConfig

            config = SESConfig()

        super().__init__(
            http_transport=config.http_transport,
            fail_silently=fail_silently,
            default_from_email=default_from_email,
            default_from_name=default_from_name,
        )
        self._config = config

    def _transport_open_args(self) -> tuple["str | type[HTTPTransport]", dict[str, Any]]:
        """Return HTTP transport configuration for Amazon SES."""
        return (self._config.http_transport, {"timeout": float(self._config.timeout)})

    async def _send_message(self, message: "EmailMessage") -> None:
        """Build, SigV4-sign, and transmit an Amazon SES v2 outbound email request."""
        transport = self._require_transport()
        _, _, from_formatted = self._resolve_from(message)
        has_html = any(mimetype == "text/html" for _, mimetype in message.alternatives)
        if not message.body and not has_html:
            msg = "Amazon SES requires either a text body or an HTML alternative"
            raise EmailDeliveryError(msg)

        destination: dict[str, list[str]] = {"ToAddresses": message.to}
        if message.cc:
            destination["CcAddresses"] = message.cc
        if message.bcc:
            destination["BccAddresses"] = message.bcc

        content_section = self._build_content_section(message)
        payload: dict[str, Any] = {
            "FromEmailAddress": from_formatted,
            "Destination": destination,
            "Content": content_section,
        }
        if message.reply_to and "Simple" in content_section:
            payload["ReplyToAddresses"] = message.reply_to

        base_url = (
            self._config.endpoint_url.rstrip("/")
            if self._config.endpoint_url
            else f"https://email.{self._config.region}.amazonaws.com"
        )
        url = f"{base_url}/v2/email/outbound-emails"
        body = msgspec.json.encode(payload)

        headers = dict(self._sign_request(url, body))
        headers.setdefault("Content-Type", "application/json")

        response = await transport.post(url, content=body, headers=headers)
        await self._raise_for_status(response)

    def _build_content_section(self, message: "EmailMessage") -> dict[str, Any]:
        """Build either ``Raw`` (MIME) or ``Simple`` SES v2 ``Content`` payload."""
        if message.attachments or message.headers:
            mime_msg = self._build_mime_message(message, include_bcc=False)
            buffer = BytesIO()
            BytesGenerator(buffer, policy=SMTP_POLICY).flatten(mime_msg)
            raw_b64 = base64.b64encode(buffer.getvalue()).decode("ascii")
            return {"Raw": {"Data": raw_b64}}

        body_section: dict[str, Any] = {}
        if message.body:
            body_section["Text"] = {"Data": message.body}
        for content, mimetype in message.alternatives:
            if mimetype == "text/html":
                body_section["Html"] = {"Data": content}
                break
        return {"Simple": {"Subject": {"Data": message.subject}, "Body": body_section}}

    def _sign_request(self, url: str, body: bytes) -> dict[str, str]:
        """Sign ``body`` using AWS Signature Version 4 via ``botocore``."""
        from botocore.auth import SigV4Auth
        from botocore.awsrequest import AWSRequest
        from botocore.credentials import Credentials
        from botocore.session import get_session

        if self._config.aws_access_key_id and self._config.aws_secret_access_key:
            credentials: Any = Credentials(
                access_key=self._config.aws_access_key_id,
                secret_key=self._config.aws_secret_access_key,
                token=self._config.aws_session_token,
            )
        else:
            session = get_session()
            credentials = session.get_credentials()
            if credentials is None:
                msg = "Amazon SES credentials could not be resolved from botocore session"
                raise EmailAuthenticationError(msg)

        request = AWSRequest(method="POST", url=url, data=body)
        SigV4Auth(credentials, "ses", self._config.region).add_auth(request)
        return dict(request.headers)
