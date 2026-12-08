"""Tests for EmailPlugin registration and Litestar DI integration."""

from unittest.mock import AsyncMock, patch

import pytest
from litestar import Litestar, get
from litestar.config.app import AppConfig
from litestar.testing import TestClient

from litestar_email import EmailConfig, EmailMessage, EmailPlugin, EmailService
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
    assert email_plugin.config.backend == "memory"


def test_plugin_registers_dependencies_and_state() -> None:
    """Test that the plugin registers dependencies, state, and signature namespace."""
    config = EmailConfig()
    plugin = EmailPlugin(config=config)
    app_config = AppConfig()

    plugin.on_app_init(app_config)

    assert config.email_service_dependency_key in app_config.dependencies
    assert config.email_service_state_key in app_config.state
    assert app_config.state[config.email_service_state_key] is config
    assert "EmailService" in app_config.signature_namespace
    assert "FileConfig" in app_config.signature_namespace
    assert "GmailConfig" in app_config.signature_namespace
    assert isinstance(plugin.get_service(app_config.state), EmailService)


def test_plugin_injects_email_service_into_handler() -> None:
    """Test that a handler receives an EmailService instance (fixes #40)."""
    InMemoryBackend.clear()

    @get("/")
    async def handler(mailer: EmailService) -> str:
        await mailer.send_message(EmailMessage(subject="Hi", body="Body", to=["user@example.com"]))
        return type(mailer).__name__

    app = Litestar(route_handlers=[handler], plugins=[EmailPlugin(config=EmailConfig(backend="memory"))])
    with TestClient(app) as client:
        response = client.get("/")

    assert response.status_code == 200
    assert response.text == "EmailService"
    assert len(InMemoryBackend.outbox) == 1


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
