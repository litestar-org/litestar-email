"""Email message containers and JSON-friendly dictionary serialization."""

import base64
from dataclasses import dataclass, field
from typing import TYPE_CHECKING, Any, Self

if TYPE_CHECKING:
    from collections.abc import Mapping

__all__ = ("EmailMessage", "EmailMultiAlternatives")


@dataclass(slots=True)
class EmailMessage:
    """Container for transactional email message metadata, body, and attachments."""

    subject: str
    body: str = ""
    from_email: str | None = None
    to: list[str] = field(default_factory=list)
    cc: list[str] = field(default_factory=list)
    bcc: list[str] = field(default_factory=list)
    reply_to: list[str] = field(default_factory=list)
    headers: dict[str, str] = field(default_factory=dict)
    attachments: list[tuple[str, bytes, str]] = field(default_factory=list)
    alternatives: list[tuple[str, str]] = field(default_factory=list)

    def attach(self, filename: str, content: bytes, mimetype: str) -> None:
        """Add a binary attachment to the email.

        Args:
            filename: Attachment filename.
            content: Raw attachment bytes.
            mimetype: MIME type (for example, ``"application/pdf"``).
        """
        self.attachments.append((filename, content, mimetype))

    def attach_alternative(self, content: str, mimetype: str) -> None:
        """Add an alternative content representation (for example, ``text/html``).

        Args:
            content: Alternative body string.
            mimetype: MIME type of the alternative content.
        """
        self.alternatives.append((content, mimetype))

    def recipients(self) -> list[str]:
        """Return combined ``to``, ``cc``, and ``bcc`` recipient addresses."""
        return self.to + self.cc + self.bcc

    def to_dict(self) -> dict[str, Any]:
        """Serialize the message to a JSON-compatible dictionary.

        Binary attachment payloads are base64-encoded ASCII strings so the
        returned mapping can be passed directly into task queues.
        """
        return {
            "subject": self.subject,
            "body": self.body,
            "from_email": self.from_email,
            "to": list(self.to),
            "cc": list(self.cc),
            "bcc": list(self.bcc),
            "reply_to": list(self.reply_to),
            "headers": dict(self.headers),
            "attachments": [
                {"filename": filename, "content": base64.b64encode(content).decode("ascii"), "mimetype": mimetype}
                for filename, content, mimetype in self.attachments
            ],
            "alternatives": [{"content": content, "mimetype": mimetype} for content, mimetype in self.alternatives],
        }

    @classmethod
    def from_dict(cls, data: "Mapping[str, Any]") -> Self:
        """Deserialize a message dictionary created by :meth:`to_dict`.

        Args:
            data: Mapping containing message fields.

        Returns:
            Reconstructed message instance.
        """
        raw_attachments = data.get("attachments", [])
        attachments: list[tuple[str, bytes, str]] = []
        for item in raw_attachments:
            filename, raw_content, mimetype = (
                (item["filename"], item["content"], item["mimetype"]) if isinstance(item, dict) else item
            )
            decoded = raw_content if isinstance(raw_content, bytes) else base64.b64decode(raw_content)
            attachments.append((str(filename), decoded, str(mimetype)))

        raw_alternatives = data.get("alternatives", [])
        alternatives: list[tuple[str, str]] = [
            (str(item["content"]), str(item["mimetype"])) if isinstance(item, dict) else (str(item[0]), str(item[1]))
            for item in raw_alternatives
        ]

        return cls(
            subject=str(data["subject"]),
            body=str(data.get("body", "")),
            from_email=data.get("from_email"),
            to=list(data.get("to", [])),
            cc=list(data.get("cc", [])),
            bcc=list(data.get("bcc", [])),
            reply_to=list(data.get("reply_to", [])),
            headers=dict(data.get("headers", {})),
            attachments=attachments,
            alternatives=alternatives,
        )


@dataclass(slots=True)
class EmailMultiAlternatives(EmailMessage):
    """Email message subclass with convenience ``html_body`` attachment."""

    html_body: str | None = None

    def __post_init__(self) -> None:
        """Attach ``html_body`` as a ``text/html`` alternative when not already present."""
        if self.html_body is not None and (self.html_body, "text/html") not in self.alternatives:
            self.attach_alternative(self.html_body, "text/html")

    def to_dict(self) -> dict[str, Any]:
        """Serialize including ``html_body``.

        Uses two-argument ``super()`` because zero-argument ``super()`` fails on
        slotted dataclasses in Python 3.11 and 3.12 when the class is recreated.
        """
        payload = super(EmailMultiAlternatives, self).to_dict()
        payload["html_body"] = self.html_body
        return payload

    @classmethod
    def from_dict(cls, data: "Mapping[str, Any]") -> Self:
        """Deserialize an :class:`EmailMultiAlternatives` without duplicating ``html_body``.

        Uses two-argument ``super()`` for Python 3.11 and 3.12 slotted-dataclass
        compatibility.
        """
        instance = super(EmailMultiAlternatives, cls).from_dict(data)
        html_body = data.get("html_body")
        if html_body is not None:
            instance.html_body = str(html_body)
            if (instance.html_body, "text/html") not in instance.alternatives:
                instance.attach_alternative(instance.html_body, "text/html")
        return instance
