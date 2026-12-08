"""Tests for EmailService lifecycle and enabled flag."""

from unittest.mock import AsyncMock, patch

import pytest
from litestar.datastructures import State

from litestar_email import AsyncServiceProvider, EmailConfig, EmailMessage, EmailService
from litestar_email.backends import InMemoryBackend

pytestmark = pytest.mark.anyio


async def test_email_service_sends_messages_memory_backend() -> None:
    """Test EmailService sends messages via the configured backend."""
    InMemoryBackend.clear()
    config = EmailConfig(backend="memory")
    service = EmailService(config)

    message = EmailMessage(subject="Test", body="Body", to=["test@example.com"])
    count = await service.send_messages([message])

    assert count == 1
    assert len(InMemoryBackend.outbox) == 1


async def test_email_service_disabled_skips_backend() -> None:
    """Test EmailConfig.enabled=False returns 0 without opening a backend."""
    mock_backend = AsyncMock()
    config = EmailConfig(backend="memory", enabled=False)

    with patch.object(EmailConfig, "get_backend", return_value=mock_backend) as get_backend_mock:
        async with config.provide_service() as mailer:
            sent = await mailer.send_message(EmailMessage(subject="Noop", body="Body", to=["u@example.com"]))

    assert sent == 0
    get_backend_mock.assert_not_called()
    mock_backend.open.assert_not_called()


def test_config_get_service_uses_state_config() -> None:
    """Test EmailConfig.get_service returns service from cached config."""
    config = EmailConfig()
    state = State({config.email_service_state_key: config})

    service = config.get_service(state)
    assert isinstance(service, EmailService)
    assert service.config is config


def test_config_get_service_uses_state_service() -> None:
    """Test EmailConfig.get_service returns cached state instance."""
    config = EmailConfig()
    service = EmailService(config)
    state = State({config.email_service_state_key: service})

    assert config.get_service(state) is service


async def test_config_provide_service_as_context_manager() -> None:
    """Test provide_service works as an async context manager."""
    InMemoryBackend.clear()
    config = EmailConfig(backend="memory")
    message = EmailMessage(subject="Test", body="Body", to=["test@example.com"])

    async with config.provide_service() as mailer:
        await mailer.send_message(message)

    assert len(InMemoryBackend.outbox) == 1


async def test_config_provide_service_as_iterator() -> None:
    """Test provide_service works as an async iterator."""
    InMemoryBackend.clear()
    config = EmailConfig(backend="memory")
    message = EmailMessage(subject="Test", body="Body", to=["test@example.com"])

    async for mailer in config.provide_service():
        await mailer.send_message(message)

    assert len(InMemoryBackend.outbox) == 1


def test_async_service_provider_has_slots() -> None:
    """Test AsyncServiceProvider declares expected __slots__."""
    assert hasattr(AsyncServiceProvider, "__slots__")
    assert "_config" in AsyncServiceProvider.__slots__
    assert "_service" in AsyncServiceProvider.__slots__
