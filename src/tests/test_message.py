"""Tests for EmailMessage and EmailMultiAlternatives containers and serialization."""

import pytest

from litestar_email import EmailMessage, EmailMultiAlternatives

pytestmark = pytest.mark.anyio


def test_email_message_creation() -> None:
    """Test that EmailMessage can be created with required fields."""
    message = EmailMessage(subject="Test Subject", body="Test body", to=["recipient@example.com"])
    assert message.subject == "Test Subject"
    assert message.body == "Test body"
    assert message.to == ["recipient@example.com"]
    assert message.from_email is None
    assert message.cc == []
    assert message.bcc == []


def test_email_message_default_empty_body() -> None:
    """Test that body defaults to an empty string for HTML-only construction."""
    message = EmailMultiAlternatives(subject="HTML Only", html_body="<p>Hello</p>", to=["user@example.com"])
    assert not message.body
    assert message.html_body == "<p>Hello</p>"
    assert message.alternatives == [("<p>Hello</p>", "text/html")]


def test_email_message_with_all_fields() -> None:
    """Test that EmailMessage accepts all optional fields."""
    message = EmailMessage(
        subject="Test Subject",
        body="Test body",
        from_email="sender@example.com",
        to=["to@example.com"],
        cc=["cc@example.com"],
        bcc=["bcc@example.com"],
        reply_to=["reply@example.com"],
        headers={"X-Custom": "value"},
    )
    assert message.from_email == "sender@example.com"
    assert message.cc == ["cc@example.com"]
    assert message.bcc == ["bcc@example.com"]
    assert message.reply_to == ["reply@example.com"]
    assert message.headers == {"X-Custom": "value"}


def test_email_message_attach() -> None:
    """Test that attachments can be added to a message."""
    message = EmailMessage(subject="Test", body="Body", to=["test@example.com"])
    message.attach("file.pdf", b"content", "application/pdf")

    assert message.attachments == [("file.pdf", b"content", "application/pdf")]


def test_email_message_attach_alternative() -> None:
    """Test that alternative content can be added to a message."""
    message = EmailMessage(subject="Test", body="Plain text", to=["test@example.com"])
    message.attach_alternative("<h1>HTML</h1>", "text/html")

    assert message.alternatives == [("<h1>HTML</h1>", "text/html")]


def test_email_message_recipients() -> None:
    """Test that recipients() combines to, cc, and bcc."""
    message = EmailMessage(
        subject="Test",
        body="Body",
        to=["to1@example.com", "to2@example.com"],
        cc=["cc@example.com"],
        bcc=["bcc@example.com"],
    )
    assert message.recipients() == ["to1@example.com", "to2@example.com", "cc@example.com", "bcc@example.com"]


def test_email_multi_alternatives_auto_attach() -> None:
    """Test that EmailMultiAlternatives auto-attaches html_body."""
    message = EmailMultiAlternatives(
        subject="Test", body="Plain text", html_body="<h1>HTML</h1>", to=["test@example.com"]
    )
    assert message.alternatives == [("<h1>HTML</h1>", "text/html")]


def test_email_multi_alternatives_no_html() -> None:
    """Test EmailMultiAlternatives without html_body."""
    message = EmailMultiAlternatives(subject="Test", body="Plain text only", to=["test@example.com"])
    assert message.alternatives == []


def test_email_message_dict_round_trip() -> None:
    """Test EmailMessage.to_dict() and from_dict() preserve binary attachments."""
    original = EmailMessage(
        subject="Invoice",
        body="Attached.",
        from_email="billing@example.com",
        to=["user@example.com"],
        cc=["cc@example.com"],
        bcc=["bcc@example.com"],
        reply_to=["support@example.com"],
        headers={"X-Invoice": "42"},
        attachments=[("invoice.bin", b"\x00\x01\xffraw", "application/octet-stream")],
        alternatives=[("<p>Attached.</p>", "text/html")],
    )
    data = original.to_dict()
    restored = EmailMessage.from_dict(data)
    assert restored == original


def test_email_multi_alternatives_dict_round_trip_no_duplicate_html() -> None:
    """Test EmailMultiAlternatives serialization does not duplicate text/html alternatives."""
    original = EmailMultiAlternatives(
        subject="Welcome", body="Plain", html_body="<h1>Welcome</h1>", to=["user@example.com"]
    )
    data = original.to_dict()
    restored = EmailMultiAlternatives.from_dict(data)
    assert restored == original
    assert restored.html_body == "<h1>Welcome</h1>"
    assert restored.alternatives == [("<h1>Welcome</h1>", "text/html")]
