"""Tests for EmailPlugin registration and Litestar DI integration."""

import warnings
from collections.abc import AsyncIterator
from dataclasses import dataclass
from types import SimpleNamespace
from typing import Annotated, Any, cast, get_args, get_origin, get_type_hints
from unittest.mock import AsyncMock, patch

import litestar.di as litestar_di
import pytest
from litestar import Litestar, get
from litestar.config.app import AppConfig
from litestar.di import NamedDependency
from litestar.exceptions import LitestarDeprecationWarning
from litestar.params import FromPath
from litestar.plugins import InitPlugin
from litestar.testing import TestClient

from litestar_email import EmailConfig, EmailMessage, EmailPlugin, EmailService, TemplateRenderer
from litestar_email._compat import resolve_dependency_scope
from litestar_email.backends import InMemoryBackend

pytestmark = pytest.mark.anyio


def test_plugin_instantiation_with_defaults() -> None:
    """Test that the plugin can be instantiated with default configuration."""
    plugin = EmailPlugin()
    assert plugin.config.backend == "console"
    assert plugin.config.from_email == "noreply@localhost"
    assert not plugin.config.from_name
    assert plugin.config.fail_silently is False
    assert plugin.config.enabled is True


def test_plugin_instantiation_with_config(email_config: EmailConfig) -> None:
    """Test that the plugin can be instantiated with custom configuration."""
    plugin = EmailPlugin(config=email_config)
    assert plugin.config.backend == "memory"
    assert plugin.config.from_email == "test@example.com"
    assert plugin.config.from_name == "Test Sender"


def test_config_defaults() -> None:
    """Test that EmailConfig has expected defaults."""
    config = EmailConfig()
    assert config.backend == "console"
    assert config.from_email == "noreply@localhost"
    assert not config.from_name
    assert config.fail_silently is False
    assert config.enabled is True
    assert config.email_service_dependency_key == "mailer"
    assert config.email_service_state_key == "mailer"


def test_plugin_with_litestar_app(app: Litestar, email_plugin: EmailPlugin) -> None:
    """Test that the plugin integrates with a Litestar application."""
    assert email_plugin in app.plugins
    assert app.plugins.get(EmailPlugin) is email_plugin
    assert email_plugin.config.backend == "memory"


def test_plugin_registers_dependencies_and_state() -> None:
    """Test that the plugin registers dependencies, state, and signature namespace."""
    config = EmailConfig()
    plugin = EmailPlugin(config=config)
    app_config = AppConfig()

    plugin.on_app_init(app_config)

    assert isinstance(plugin, InitPlugin)
    assert config.email_service_dependency_key in app_config.dependencies
    assert config.email_service_state_key in app_config.state
    assert app_config.state[config.email_service_state_key] is config
    assert "EmailService" in app_config.signature_namespace
    assert "FileConfig" in app_config.signature_namespace
    assert "GmailConfig" in app_config.signature_namespace
    assert app_config.signature_namespace["TemplateRenderer"] is TemplateRenderer
    assert isinstance(plugin.get_service(app_config.state), EmailService)


def test_plugin_injects_email_service_into_handler() -> None:
    """Test that a handler receives an EmailService without Litestar deprecation warnings."""
    InMemoryBackend.clear()

    @get("/welcome/{email:str}")
    async def handler(email: FromPath[str], mailer: NamedDependency[EmailService]) -> str:
        await mailer.send_message(EmailMessage(subject="Hi", body="Body", to=[email]))
        return type(mailer).__name__

    with warnings.catch_warnings(record=True) as recorded:
        warnings.simplefilter("always", LitestarDeprecationWarning)
        app = Litestar(route_handlers=[handler], plugins=[EmailPlugin(config=EmailConfig(backend="memory"))])
        with TestClient(app) as client:
            response = client.get("/welcome/user@example.com")

    deprecation_warnings = [w for w in recorded if issubclass(w.category, LitestarDeprecationWarning)]
    assert deprecation_warnings == []
    assert response.status_code == 200
    assert response.text == "EmailService"
    assert len(InMemoryBackend.outbox) == 1
    assert InMemoryBackend.outbox[0].to == ["user@example.com"]


def test_plugin_closes_backend_when_handler_raises() -> None:
    """Test that request-scoped DI closes the opened backend even when a handler raises."""
    mock_backend = AsyncMock()
    mock_backend.send_messages.return_value = 1

    @get("/fail")
    async def handler(mailer: NamedDependency[EmailService]) -> str:
        await mailer.send_message(EmailMessage(subject="Hi", body="Body", to=["user@example.com"]))
        msg = "handler failure"
        raise RuntimeError(msg)

    app = Litestar(route_handlers=[handler], plugins=[EmailPlugin(config=EmailConfig(backend="memory"))])
    with (
        patch.object(EmailConfig, "get_backend", return_value=mock_backend),
        TestClient(app, raise_server_exceptions=False) as client,
    ):
        response = client.get("/fail")

    assert response.status_code == 500
    mock_backend.open.assert_awaited_once()
    mock_backend.send_messages.assert_awaited_once()
    mock_backend.close.assert_awaited_once()


async def test_dependency_provider_lazy_opens_reuses_and_closes_backend() -> None:
    """Test that the DI async generator opens lazily on first send and closes on exit."""
    InMemoryBackend.clear()
    config = EmailConfig(backend="memory")
    provider = config._provide_service_dependency()
    mailer = await anext(provider)
    assert isinstance(mailer, EmailService)
    initial_backend = mailer._backend
    assert initial_backend is None

    await mailer.send_message(EmailMessage(subject="First", body="1", to=["a@example.com"]))
    first_backend = mailer._backend
    assert first_backend is not None

    await mailer.send_message(EmailMessage(subject="Second", body="2", to=["b@example.com"]))
    assert mailer._backend is first_backend

    with pytest.raises(StopAsyncIteration):
        await anext(provider)
    final_backend = mailer._backend
    assert final_backend is None


async def test_dependency_provider_skips_open_when_handler_does_not_send() -> None:
    """Test that unused EmailService injection never opens a backend connection."""
    mock_backend = AsyncMock()
    config = EmailConfig(backend="memory")

    with patch.object(EmailConfig, "get_backend", return_value=mock_backend) as get_backend_mock:
        async with config.provide_service():
            pass

    get_backend_mock.assert_not_called()
    mock_backend.open.assert_not_called()
    mock_backend.close.assert_not_called()


def test_provider_return_annotation_resolves_without_signature_namespace() -> None:
    """Test that the DI provider exposes the runtime EmailService class."""
    hints = get_type_hints(EmailConfig._provide_service_dependency, include_extras=True)
    assert hints["return"] == AsyncIterator[EmailService]


def test_plugin_preserves_existing_app_config_entries() -> None:
    """Test that on_app_init preserves caller-supplied dependencies, namespace, and state."""

    class _CustomMailer:
        __slots__ = ()

    custom_dep: Any = object()
    custom_state = EmailConfig(backend="console", from_email="custom@example.com")
    config = EmailConfig(backend="memory")
    app_config: Any = AppConfig(
        dependencies={"mailer": custom_dep}, signature_namespace={"EmailService": _CustomMailer}
    )
    app_config.state["mailer"] = custom_state

    EmailPlugin(config=config).on_app_init(app_config)

    assert app_config.dependencies["mailer"] is custom_dep
    assert app_config.signature_namespace["EmailService"] is _CustomMailer
    assert app_config.state["mailer"] is custom_state


@pytest.mark.parametrize(
    ("scopes", "expected"),
    [
        (None, "handler"),
        ([], "handler"),
        (["app", "request", "handler"], "handler"),
        (["app", "request"], "request"),
        (["custom"], "custom"),
        (["handler", "outer"], "handler"),
    ],
)
def test_resolve_dependency_scope(scopes: list[str] | None, expected: str) -> None:
    """Test scope selection prefers handler and falls back to the innermost scope."""
    app_config: Any = SimpleNamespace(dependency_scopes=scopes)
    assert resolve_dependency_scope(app_config) == expected


def test_compat_builds_v3_named_and_typed_providers(monkeypatch: pytest.MonkeyPatch) -> None:
    """Test that Litestar 3 mode registers named and delegating typed providers without clobbering."""

    @dataclass(slots=True, kw_only=True)
    class _FakeProvider:
        fn: Any
        key: Any
        kind: str
        scope: str = "handler"
        sync_to_thread: bool | None = None

    def _make_provider(
        fn: Any, *, key: Any, kind: str, scope: str = "handler", sync_to_thread: bool | None = None
    ) -> _FakeProvider:
        return _FakeProvider(fn=fn, key=key, kind=kind, scope=scope, sync_to_thread=sync_to_thread)

    @dataclass(slots=True, kw_only=True)
    class _FakeDependency:
        key: str
        kind: str

    monkeypatch.setattr(litestar_di, "Provider", _make_provider, raising=False)
    monkeypatch.setattr(litestar_di, "Dependency", _FakeDependency, raising=False)
    monkeypatch.setattr(litestar_di, "TypeDependency", Annotated, raising=False)

    config = EmailConfig(backend="memory", email_service_dependency_key="billing_mailer")
    app_config: Any = SimpleNamespace(
        dependencies={}, dependency_scopes=["app", "request"], signature_namespace={}, state={}
    )
    EmailPlugin(config=config).on_app_init(app_config)

    named = app_config.dependencies["billing_mailer"]
    typed = app_config.dependencies[EmailService]
    assert named.kind == "named"
    assert named.scope == "request"
    assert named.sync_to_thread is None
    assert typed.kind == "type"
    assert typed.key is EmailService
    assert typed.scope == "request"
    assert typed.sync_to_thread is False

    value_annotation = typed.fn.__annotations__["value"]
    assert get_origin(value_annotation) is Annotated
    target, marker = get_args(value_annotation)
    assert target is EmailService
    assert isinstance(marker, _FakeDependency)
    assert marker.key == "billing_mailer"
    assert marker.kind == "named"
    sentinel = EmailService(config)
    assert typed.fn(sentinel) is sentinel

    custom_typed = object()
    app_config_with_override: Any = SimpleNamespace(
        dependencies={EmailService: custom_typed}, dependency_scopes=None, signature_namespace={}, state={}
    )
    EmailPlugin(config=config).on_app_init(app_config_with_override)
    assert app_config_with_override.dependencies[EmailService] is custom_typed


def test_plugin_injects_email_service_by_type_and_shares_with_named() -> None:
    """Test Litestar 3 TypeDependency shares the named EmailService instance and honors overrides."""
    type_dependency: Any = getattr(litestar_di, "TypeDependency", None)
    provider_cls: Any = getattr(litestar_di, "Provider", None)
    if type_dependency is None or provider_cls is None:
        pytest.skip("TypeDependency requires Litestar 3")

    async def _handler(mailer: NamedDependency[EmailService], service: Any) -> dict[str, bool]:
        return {"same": mailer is service}

    _handler.__annotations__["service"] = type_dependency[EmailService]
    handler = get("/both")(_handler)
    app = Litestar(route_handlers=[handler], plugins=[EmailPlugin(config=EmailConfig(backend="memory"))])
    with TestClient(app) as client:
        response = client.get("/both")
    assert response.status_code == 200
    assert response.json() == {"same": True}

    override_service = EmailService(EmailConfig(backend="console"))

    async def _override_handler(service: Any) -> bool:
        return service is override_service

    _override_handler.__annotations__["service"] = type_dependency[EmailService]
    override_handler = get("/override")(_override_handler)
    override_deps: Any = {"mailer": provider_cls(lambda: override_service, key="mailer", sync_to_thread=False)}
    override_app = Litestar(
        route_handlers=[override_handler],
        dependencies=cast("Any", override_deps),
        plugins=[EmailPlugin(config=EmailConfig(backend="memory"))],
    )
    with TestClient(override_app) as client:
        override_response = client.get("/override")
    assert override_response.status_code == 200
    assert override_response.json() is True
