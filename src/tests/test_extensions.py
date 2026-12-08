"""Tests for optional litestar_email.extensions and typing facade."""

from datetime import UTC, datetime, timedelta
from pathlib import Path
from unittest.mock import AsyncMock, MagicMock, patch

import pytest
from dishka import Scope, make_async_container
from litestar_queues import NonRetryableError
from litestar_security.accounts import NotificationCommand

from litestar_email import EmailConfig, EmailMessage, EmailMultiAlternatives, EmailService, TemplateRenderer
from litestar_email.backends import InMemoryBackend
from litestar_email.exceptions import EmailAuthenticationError, MissingDependencyError
from litestar_email.extensions.dishka import EmailProvider
from litestar_email.extensions.queues import create_send_email_task, enqueue_email
from litestar_email.extensions.security import SecurityEmailDispatcher
from litestar_email.typing import (
    DISHKA_INSTALLED,
    HTTPX2_INSTALLED,
    LITESTAR_QUEUES_INSTALLED,
    LITESTAR_SECURITY_INSTALLED,
    import_optional,
    require_dependency,
)
from litestar_email.utils import dependencies

pytestmark = pytest.mark.anyio


def test_typing_facade_flags_and_helpers(monkeypatch: pytest.MonkeyPatch) -> None:
    """Test typing facade flags, import_optional, and require_dependency."""
    assert bool(HTTPX2_INSTALLED) is True
    assert bool(DISHKA_INSTALLED) is True
    assert bool(LITESTAR_QUEUES_INSTALLED) is True
    assert bool(LITESTAR_SECURITY_INSTALLED) is True
    assert import_optional("nonexistent_pkg_xyz") is None

    monkeypatch.setattr(dependencies, "_dependency_cache", {"dishka": False})
    with pytest.raises(MissingDependencyError, match="dishka"):
        require_dependency("dishka")


async def test_dishka_email_provider_scopes(tmp_path: Path) -> None:
    """Test EmailProvider registers EmailConfig, EmailService, and TemplateRenderer."""
    InMemoryBackend.clear()
    config = EmailConfig(backend="memory", from_email="noreply@example.com")
    renderer = TemplateRenderer(tmp_path)
    container = make_async_container(EmailProvider(config, renderer=renderer))
    try:
        resolved_config = await container.get(EmailConfig)
        resolved_renderer = await container.get(TemplateRenderer)
        assert resolved_config is config
        assert resolved_renderer is renderer

        async with container(scope=Scope.REQUEST) as request_container:
            mailer = await request_container.get(EmailService)
            assert isinstance(mailer, EmailService)
            backend_before = mailer._backend
            assert backend_before is None
            await mailer.send_message(EmailMessage(subject="Dishka", body="Hi", to=["u@example.com"]))
            backend_after = mailer._backend
            assert backend_after is not None

        closed_backend = mailer._backend
        assert closed_backend is None
    finally:
        await container.close()

    assert len(InMemoryBackend.outbox) == 1


def test_dishka_provider_missing_dependency(monkeypatch: pytest.MonkeyPatch) -> None:
    """Test EmailProvider fails cleanly when dishka is unavailable."""
    monkeypatch.setattr(dependencies, "_dependency_cache", {"dishka": False})
    with pytest.raises(MissingDependencyError, match="dishka"):
        EmailProvider(EmailConfig())


async def test_queues_extension_create_task_and_enqueue() -> None:
    """Test create_send_email_task delivers messages and enqueue_email passes serialized dict."""
    InMemoryBackend.clear()
    config = EmailConfig(backend="memory", from_email="noreply@example.com")
    email_task = create_send_email_task(config, name="test.email.send.ok", queue="emails", retries=2)

    assert email_task.name == "test.email.send.ok"
    assert email_task.queue == "emails"
    assert email_task.retries == 2

    message = EmailMultiAlternatives(
        subject="Queued",
        body="Plain",
        html_body="<p>HTML</p>",
        to=["user@example.com"],
        attachments=[("note.txt", b"bytes", "text/plain")],
    )
    sent = await email_task.function(message.to_dict())
    assert sent == 1
    assert len(InMemoryBackend.outbox) == 1
    assert InMemoryBackend.outbox[0].attachments == [("note.txt", b"bytes", "text/plain")]

    fake_task = MagicMock()
    scoped_task = MagicMock()
    scoped_task.enqueue = AsyncMock(return_value="job-1")
    fake_task.using.return_value = scoped_task

    handle = await enqueue_email(fake_task, message, key="dedupe-1")
    assert handle == "job-1"
    fake_task.using.assert_called_once_with(key="dedupe-1")
    scoped_task.enqueue.assert_awaited_once_with(payload=message.to_dict())


async def test_queues_extension_maps_auth_error_to_non_retryable() -> None:
    """Test EmailAuthenticationError converts to litestar_queues.NonRetryableError."""

    class _FailingBackend(InMemoryBackend):
        __slots__ = ()

        async def send_messages(self, messages: list[EmailMessage]) -> int:
            msg = "invalid api key"
            raise EmailAuthenticationError(msg)

    config = EmailConfig(backend="memory")
    email_task = create_send_email_task(config, name="test.email.send.auth_fail")
    payload = EmailMessage(subject="Fail", body="Body", to=["u@example.com"]).to_dict()

    with (
        patch.object(EmailConfig, "get_backend", return_value=_FailingBackend()),
        pytest.raises(NonRetryableError, match="invalid api key"),
    ):
        await email_task.function(payload)


def test_queues_extension_missing_dependency(monkeypatch: pytest.MonkeyPatch) -> None:
    """Test queues helpers raise MissingDependencyError when litestar-queues is absent."""
    monkeypatch.setattr(dependencies, "_dependency_cache", {"litestar_queues": False})
    with pytest.raises(MissingDependencyError, match="litestar-queues"):
        create_send_email_task(EmailConfig())


async def test_security_dispatcher_direct_and_enqueued(tmp_path: Path) -> None:
    """Test SecurityEmailDispatcher renders NotificationCommand for direct and queued dispatch."""
    InMemoryBackend.clear()
    (tmp_path / "email-verification.html").write_text(
        '<p>Verify <a href="{{VERIFICATION_URL}}">{{TOKEN}}</a> ({{EXPIRES_HOURS}}h)</p>', encoding="utf-8"
    )
    renderer = TemplateRenderer(tmp_path, aliases={"local.verify": "email-verification"}, url_keys={"VERIFICATION_URL"})
    notification = NotificationCommand(
        template="local.verify",
        destination="user@example.com",
        token="tok_abc.secret",
        expires_at=datetime.now(UTC) + timedelta(hours=2),
        return_url="https://app.example.com/verify",
    )

    config = EmailConfig(backend="memory", from_email="auth@example.com")
    async with config.provide_service() as mailer:
        dispatcher = SecurityEmailDispatcher(
            renderer, mailer=mailer, url_builders={"local.verify": lambda n: f"{n.return_url}?token={n.token}"}
        )
        sent = await dispatcher.dispatch(notification)

    assert sent == 1
    assert len(InMemoryBackend.outbox) == 1
    delivered = InMemoryBackend.outbox[0]
    assert delivered.subject == "Verify your email address"
    assert delivered.to == ["user@example.com"]
    assert "tok_abc.secret" in delivered.body

    queued: list[EmailMultiAlternatives] = []

    async def _enqueue(msg: EmailMultiAlternatives) -> str:
        queued.append(msg)
        return "queued-id"

    queued_dispatcher = SecurityEmailDispatcher(renderer, enqueue=_enqueue)
    result = await queued_dispatcher.dispatch(notification)
    assert result == "queued-id"
    assert len(queued) == 1


def test_security_dispatcher_missing_dependency(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """Test SecurityEmailDispatcher raises MissingDependencyError when litestar-security is absent."""
    monkeypatch.setattr(dependencies, "_dependency_cache", {"litestar_security": False})
    with pytest.raises(MissingDependencyError, match="litestar-security"):
        SecurityEmailDispatcher(TemplateRenderer(tmp_path))
