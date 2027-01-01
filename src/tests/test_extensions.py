"""Tests for optional litestar_email.extensions and typing facade."""

import threading
from collections.abc import AsyncGenerator
from contextlib import asynccontextmanager
from datetime import UTC, datetime, timedelta
from importlib.util import find_spec
from pathlib import Path
from typing import Any
from unittest.mock import AsyncMock, MagicMock, patch

import pytest
from litestar import Litestar, Request, get
from litestar.middleware import ASGIMiddleware
from litestar.testing import TestClient

from litestar_email import (
    EmailConfig,
    EmailMessage,
    EmailMultiAlternatives,
    EmailPlugin,
    EmailService,
    TemplateRenderer,
    _typing,
)
from litestar_email.backends import InMemoryBackend
from litestar_email.exceptions import EmailAuthenticationError, MissingDependencyError
from litestar_email.extensions.queues import create_send_email_task, enqueue_email
from litestar_email.extensions.security import SecurityEmailDispatcher
from litestar_email.typing import (
    HTTPX2_INSTALLED,
    HTTPX_INSTALLED,
    LITESTAR_QUEUES_INSTALLED,
    LITESTAR_SECURITY_INSTALLED,
    import_optional,
    module_available,
    require_dependency,
)
from litestar_email.utils import dependencies

pytestmark = pytest.mark.anyio

_REPO_ROOT = Path(__file__).resolve().parents[2]


def test_typing_facade_flags_and_helpers(monkeypatch: pytest.MonkeyPatch) -> None:
    """Test typing facade flags, import_optional, and require_dependency."""
    assert bool(HTTPX_INSTALLED) is True
    assert bool(HTTPX2_INSTALLED) is True
    assert bool(LITESTAR_QUEUES_INSTALLED) is (find_spec("litestar_queues") is not None)
    assert bool(LITESTAR_SECURITY_INSTALLED) is (find_spec("litestar_security") is not None)
    assert import_optional("nonexistent_pkg_xyz") is None

    monkeypatch.setattr(dependencies, "_dependency_cache", {"aiosmtplib": False})
    with pytest.raises(MissingDependencyError, match=r"litestar-email\[smtp\]"):
        require_dependency("aiosmtplib")


@pytest.mark.parametrize(
    ("target", "exc", "should_raise"),
    [
        ("fake_pkg.sub", ModuleNotFoundError("no sub", name="fake_pkg.sub"), False),
        ("fake_pkg.sub", ModuleNotFoundError("no root", name="fake_pkg"), False),
        ("fake_pkg", ModuleNotFoundError("no inner", name="missing_inner"), True),
        ("fake_pkg", ImportError("cannot import symbol"), True),
    ],
)
def test_import_optional_narrows_module_not_found(
    monkeypatch: pytest.MonkeyPatch, target: str, exc: ImportError, should_raise: bool
) -> None:
    """Test import_optional returns None only when the target or parent module is missing."""
    monkeypatch.setattr(dependencies, "_dependency_cache", {target: True})

    def _raise(_name: str) -> Any:
        raise exc

    monkeypatch.setattr(_typing, "import_module", _raise)
    if should_raise:
        with pytest.raises(type(exc)):
            import_optional(target)
    else:
        assert import_optional(target) is None


def test_lazy_attr_propagates_transitive_import_error(monkeypatch: pytest.MonkeyPatch) -> None:
    """Test lazy attribute lookup propagates transitive ModuleNotFoundError from an installed package."""
    monkeypatch.setattr(dependencies, "_dependency_cache", {"litestar_queues": True})

    def _raise(_name: str) -> Any:
        msg = "No module named 'missing_transitive'"
        raise ModuleNotFoundError(msg, name="missing_transitive")

    monkeypatch.setattr(_typing, "import_module", _raise)
    with pytest.raises(ModuleNotFoundError, match="missing_transitive"):
        assert _typing.QueueRetryBackoff is not None


def test_module_available_handles_find_spec_value_error(monkeypatch: pytest.MonkeyPatch) -> None:
    """Test module_available returns False when importlib.util.find_spec raises ValueError."""
    monkeypatch.setattr(dependencies, "_dependency_cache", {})
    monkeypatch.setattr(dependencies, "find_spec", MagicMock(side_effect=ValueError("__spec__ is None")))
    assert module_available("broken_spec_pkg") is False


async def test_generic_external_di_container_lifecycle(tmp_path: Path) -> None:
    """Test wiring EmailConfig, TemplateRenderer, and provide_service into a scoped container."""
    InMemoryBackend.clear()
    config = EmailConfig(backend="memory", from_email="noreply@example.com")
    renderer = TemplateRenderer(tmp_path)

    class _ScopedContainer:
        __slots__ = ("_singletons",)

        def __init__(self, singletons: dict[type[Any], Any]) -> None:
            self._singletons = singletons

        def get_app(self, key: type[Any]) -> Any:
            return self._singletons[key]

        @asynccontextmanager
        async def request_mailer(self) -> AsyncGenerator[EmailService, None]:
            async with self.get_app(EmailConfig).provide_service() as mailer:
                yield mailer

    container = _ScopedContainer({EmailConfig: config, TemplateRenderer: renderer})
    assert container.get_app(EmailConfig) is config
    assert container.get_app(TemplateRenderer) is renderer

    async with container.request_mailer() as mailer:
        assert isinstance(mailer, EmailService)
        backend_before = mailer._backend
        assert backend_before is None
        await mailer.send_message(EmailMessage(subject="Scoped", body="Hi", to=["u@example.com"]))
        backend_after = mailer._backend
        assert backend_after is not None

    closed_backend = mailer._backend
    assert closed_backend is None
    assert len(InMemoryBackend.outbox) == 1


def test_source_and_docs_have_no_dishka_references() -> None:
    """Test package source and active docs stay container-agnostic with no Dishka references."""
    source_root = _REPO_ROOT / "src" / "litestar_email"
    active_docs = [
        _REPO_ROOT / "README.md",
        _REPO_ROOT / "docs" / "index.rst",
        _REPO_ROOT / "docs" / "conf.py",
        _REPO_ROOT / "docs" / "usage" / "quickstart.rst",
        _REPO_ROOT / "docs" / "usage" / "extensions.rst",
        _REPO_ROOT / "docs" / "reference" / "api.rst",
    ]
    candidates = [*sorted(source_root.rglob("*.py")), *active_docs]
    offenders = [
        str(path.relative_to(_REPO_ROOT)) for path in candidates if "dishka" in path.read_text(encoding="utf-8").lower()
    ]
    assert offenders == []


def test_external_di_container_with_svcs(tmp_path: Path) -> None:
    """Test wiring EmailConfig, TemplateRenderer, and EmailService into an svcs container on Litestar."""
    svcs = pytest.importorskip("svcs")
    InMemoryBackend.clear()
    (tmp_path / "welcome.html").write_text("<p>Hi {{NAME}}</p>", encoding="utf-8")
    renderer = TemplateRenderer(tmp_path)
    captured_services: list[EmailService] = []
    registry_closed = False

    async def _provide_mailer(svcs_container: Any) -> AsyncGenerator[EmailService, None]:
        email_config: EmailConfig = svcs_container.get(EmailConfig)
        async with email_config.provide_service() as mailer:
            captured_services.append(mailer)
            yield mailer

    @asynccontextmanager
    async def _container_lifespan(litestar_app: Litestar) -> AsyncGenerator[None, None]:
        nonlocal registry_closed
        registry = svcs.Registry()
        registry.register_value(EmailConfig, litestar_app.plugins.get(EmailPlugin).config)
        registry.register_value(TemplateRenderer, renderer)
        registry.register_factory(EmailService, _provide_mailer)
        litestar_app.state.external_di_registry = registry
        try:
            yield
        finally:
            await registry.aclose()
            registry_closed = True

    class _ContainerScopeMiddleware(ASGIMiddleware):
        async def handle(self, scope: Any, receive: Any, send: Any, next_app: Any) -> None:
            registry = scope["app"].state.external_di_registry
            async with svcs.Container(registry) as container:
                scope.setdefault("state", {})["external_container"] = container
                await next_app(scope, receive, send)

    @get("/svcs-send")
    async def send_via_container(request: Request[Any, Any, Any]) -> dict[str, Any]:
        container = request.state.external_container
        mailer: EmailService = await container.aget(EmailService)
        tmpl: TemplateRenderer = container.get(TemplateRenderer)
        opened_before = mailer._backend is not None
        message = tmpl.render_message("welcome", to="user@example.com", subject="Hi", context={"NAME": "Ada"})
        sent = await mailer.send_message(message)
        return {"sent": sent, "opened_before": opened_before, "opened_after": mailer._backend is not None}

    app = Litestar(
        route_handlers=[send_via_container],
        plugins=[EmailPlugin(config=EmailConfig(backend="memory", from_email="noreply@example.com"))],
        lifespan=[_container_lifespan],
        middleware=[_ContainerScopeMiddleware()],
    )
    with TestClient(app) as client:
        response = client.get("/svcs-send")

    assert response.status_code == 200, response.text
    assert response.json() == {"sent": 1, "opened_before": False, "opened_after": True}
    assert len(captured_services) == 1
    assert captured_services[0]._backend is None
    assert len(InMemoryBackend.outbox) == 1
    assert registry_closed is True


def test_fallback_queue_retry_backoff_includes_jitter() -> None:
    """Test fallback RetryBackoff shim matches litestar-queues jitter parameter."""
    backoff = _typing._FallbackQueueRetryBackoff(initial_delay=1.0, multiplier=2.0, max_delay=10.0, jitter=0.5)
    assert backoff.jitter == 0.5


async def test_queues_extension_create_task_and_enqueue() -> None:
    """Test create_send_email_task delivers messages and enqueue_email passes serialized dict."""
    pytest.importorskip("litestar_queues")
    InMemoryBackend.clear()
    config = EmailConfig(backend="memory", from_email="noreply@example.com")
    email_task = create_send_email_task(config, name="test.email.send.ok", queue="emails", retries=2)

    assert email_task.name == "test.email.send.ok"
    assert email_task.queue == "emails"
    assert email_task.retries == 2
    assert email_task.non_retryable == (EmailAuthenticationError,)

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
    litestar_queues = pytest.importorskip("litestar_queues")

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
        pytest.raises(litestar_queues.NonRetryableError, match="invalid api key"),
    ):
        await email_task.function(payload)


def test_queues_extension_missing_dependency(monkeypatch: pytest.MonkeyPatch) -> None:
    """Test queues helpers raise MissingDependencyError when litestar-queues is absent."""
    monkeypatch.setattr(dependencies, "_dependency_cache", {"litestar_queues": False})
    with pytest.raises(MissingDependencyError, match="litestar-queues"):
        create_send_email_task(EmailConfig())


async def test_security_dispatcher_direct_and_enqueued(tmp_path: Path) -> None:
    """Test SecurityEmailDispatcher renders NotificationCommand for direct and queued dispatch."""
    accounts = pytest.importorskip("litestar_security.accounts")
    InMemoryBackend.clear()
    (tmp_path / "email-verification.html").write_text(
        '<p>Verify <a href="{{VERIFICATION_URL}}">{{TOKEN}}</a> ({{EXPIRES_HOURS}}h)</p>', encoding="utf-8"
    )
    renderer = TemplateRenderer(tmp_path, aliases={"local.verify": "email-verification"}, url_keys={"VERIFICATION_URL"})
    notification = accounts.NotificationCommand(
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


async def test_security_dispatcher_offloads_uncached_template_load_only(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Test uncached dispatch reads templates on a worker thread while cache hits and url_builders stay inline."""
    accounts = pytest.importorskip("litestar_security.accounts")
    InMemoryBackend.clear()
    (tmp_path / "verify.html").write_text("<p>{{ACTION_URL}}</p>", encoding="utf-8")
    renderer = TemplateRenderer(tmp_path, aliases={"local.verify": "verify"}, url_keys={"ACTION_URL"})
    notification = accounts.NotificationCommand(
        template="local.verify",
        destination="user@example.com",
        token="tok",
        expires_at=datetime.now(UTC) + timedelta(hours=1),
        return_url="https://app.example.com/verify",
    )

    loop_tid = threading.get_ident()
    read_tids: list[int] = []
    builder_tids: list[int] = []
    original_read_text = Path.read_text

    def _tracked_read_text(path: Path, *args: Any, **kwargs: Any) -> str:
        if path.name == "verify.html":
            read_tids.append(threading.get_ident())
        return original_read_text(path, *args, **kwargs)

    def _build_url(item: Any) -> str:
        builder_tids.append(threading.get_ident())
        return f"{item.return_url}?token={item.token}"

    monkeypatch.setattr(Path, "read_text", _tracked_read_text)
    assert renderer.is_cached("local.verify") is False

    config = EmailConfig(backend="memory", from_email="auth@example.com")
    async with config.provide_service() as mailer:
        dispatcher = SecurityEmailDispatcher(renderer, mailer=mailer, url_builders={"local.verify": _build_url})
        await dispatcher.dispatch(notification)
        await dispatcher.dispatch(notification)

    assert renderer.is_cached("local.verify") is True
    assert len(read_tids) == 1
    assert read_tids[0] != loop_tid
    assert builder_tids == [loop_tid, loop_tid]
