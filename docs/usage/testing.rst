Testing Email Functionality
===========================

``litestar-email`` provides built-in backends and native ``httpx.MockTransport`` injection so tests stay fast and isolated.

InMemoryBackend
---------------

:class:`~litestar_email.backends.memory.InMemoryBackend` stores sent messages in a class-level ``outbox`` list:

.. code-block:: python

    import pytest
    from litestar_email.backends import InMemoryBackend

    @pytest.fixture(autouse=True)
    def clear_outbox() -> None:
        InMemoryBackend.clear()

    async def test_sends_welcome_email() -> None:
        assert len(InMemoryBackend.outbox) == 1
        assert InMemoryBackend.outbox[0].subject == "Welcome"

ConsoleBackend
--------------

Capture formatted plain-text output with ``io.StringIO``:

.. code-block:: python

    from io import StringIO
    from litestar_email import EmailMessage
    from litestar_email.backends import ConsoleBackend

    stream = StringIO()
    backend = ConsoleBackend(stream=stream)
    await backend.send_messages([EmailMessage(subject="Welcome", body="Hi", to=["u@example.com"])])
    assert "Welcome" in stream.getvalue()

FileBackend
-----------

Write inspectable RFC 5322 ``.eml`` or ``.txt`` files into pytest's ``tmp_path``:

.. code-block:: python

    import email
    from pathlib import Path
    from litestar_email import EmailConfig, EmailMessage, FileConfig

    async def test_writes_eml(tmp_path: Path) -> None:
        config = EmailConfig(backend=FileConfig(path=tmp_path), from_email="noreply@example.com")
        async with config.provide_service() as mailer:
            await mailer.send_message(EmailMessage(subject="Receipt", body="Paid", to=["u@example.com"]))

        files = list(tmp_path.glob("*.eml"))
        assert len(files) == 1
        parsed = email.message_from_bytes(files[0].read_bytes())
        assert parsed["Subject"] == "Receipt"

Mocking API Backends with ``httpx.MockTransport``
-------------------------------------------------

Every HTTP API backend config accepts a custom ``http_transport`` class, so you can pass :class:`~litestar_email.transports.httpx.HttpxTransport` backed by ``httpx.MockTransport`` without external patching libraries (:class:`~litestar_email.transports.httpx2.Httpx2Transport` accepts ``httpx2.MockTransport`` the same way):

.. code-block:: python

    import httpx
    import pytest
    from litestar_email import EmailMessage, ResendBackend, ResendConfig
    from litestar_email.exceptions import EmailRateLimitError
    from litestar_email.transports.httpx import HttpxTransport

    def mock_transport(handler) -> type[HttpxTransport]:
        class InjectedTransport(HttpxTransport):
            __slots__ = ()

            def __init__(self) -> None:
                super().__init__(transport=httpx.MockTransport(handler))

        return InjectedTransport

    async def test_resend_sends_email() -> None:
        config = ResendConfig(
            api_key="re_test_key",
            http_transport=mock_transport(lambda _req: httpx.Response(200, json={"id": "msg_123"})),
        )
        backend = ResendBackend(config=config)
        count = await backend.send_messages(
            [EmailMessage(subject="Test", body="Body", from_email="s@example.com", to=["r@example.com"])]
        )
        assert count == 1

    async def test_resend_rate_limit() -> None:
        config = ResendConfig(
            api_key="re_test_key",
            http_transport=mock_transport(lambda _req: httpx.Response(429, headers={"Retry-After": "60"})),
        )
        backend = ResendBackend(config=config)
        with pytest.raises(EmailRateLimitError) as exc_info:
            await backend.send_messages([EmailMessage(subject="Test", body="Body", to=["r@example.com"])])
        assert exc_info.value.retry_after == 60

Container Integration with ``pytest-databases``
-----------------------------------------------

Use `pytest-databases <https://github.com/litestar-org/pytest-databases>`_ (``>=0.22.0``) to run ephemeral `Mailpit <https://github.com/axllent/mailpit>`_ and MailDotNull containers on Docker or Podman without starting containers manually. Pass ``--skip-unavailable-runtime`` to skip container tests when no daemon is running.

Register only the plugins you need in your root ``conftest.py`` (or call ``register_plugins(config, "mailpit", "maildotnull")`` in an integration subdirectory ``conftest.py``):

.. code-block:: python

    from pytest_databases.docker.maildotnull import MailDotNullService
    from pytest_databases.docker.mailpit import MailpitService

    from litestar_email import EmailConfig, EmailMessage, ResendConfig, SMTPConfig

    pytest_plugins = ("pytest_databases.docker.mailpit", "pytest_databases.docker.maildotnull")

    async def test_smtp_sends_email(mailpit_inbox: MailpitService) -> None:
        config = EmailConfig(
            backend=SMTPConfig(**mailpit_inbox.connection_config),
            from_email="test@example.com",
        )
        async with config.provide_service() as mailer:
            count = await mailer.send_message(
                EmailMessage(subject="Integration Test", body="Hello Mailpit", to=["recipient@example.com"])
            )
        assert count == 1
        messages = mailpit_inbox.wait_for_messages(1, timeout=5.0)
        assert messages[0]["Subject"] == "Integration Test"

    async def test_resend_sends_email(maildotnull_inbox: MailDotNullService) -> None:
        config = EmailConfig(
            backend=ResendConfig(
                api_key="re_test_key",
                api_url=maildotnull_inbox.provider_base_url("resend"),
            ),
            from_email="test@example.com",
        )
        async with config.provide_service() as mailer:
            assert await mailer.send_message(EmailMessage(subject="API Test", body="Hello", to=["u@example.com"])) == 1
        messages = maildotnull_inbox.wait_for_messages(1, timeout=5.0)
        assert messages[0]["subject"] == "API Test"

``mailpit_inbox`` and ``maildotnull_inbox`` clear captured messages before and after each test, and ``maildotnull_inbox`` also resets fault-injection settings (such as ``error_testing(http="rate-limit")``). Under ``pytest-xdist``, both default to one container per worker so tests stay isolated.

For manual local inspection outside pytest, run:

.. code-block:: bash

    make start-mail
    make stop-mail
    make mail-logs
