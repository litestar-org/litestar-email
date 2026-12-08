Testing Email Functionality
===========================

``litestar-email`` provides built-in backends and native ``httpx2.MockTransport`` injection so tests stay fast and isolated.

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

Mocking API Backends with ``httpx2.MockTransport``
--------------------------------------------------

Every HTTP API backend config accepts a custom ``http_transport`` class, so you can pass :class:`~litestar_email.transports.httpx2.Httpx2Transport` backed by ``httpx2.MockTransport`` without external patching libraries:

.. code-block:: python

    import httpx2
    import pytest
    from litestar_email import EmailMessage, ResendBackend, ResendConfig
    from litestar_email.exceptions import EmailRateLimitError
    from litestar_email.transports.httpx2 import Httpx2Transport

    def mock_transport(handler) -> type[Httpx2Transport]:
        class InjectedTransport(Httpx2Transport):
            __slots__ = ()

            def __init__(self) -> None:
                super().__init__(transport=httpx2.MockTransport(handler))

        return InjectedTransport

    async def test_resend_sends_email() -> None:
        config = ResendConfig(
            api_key="re_test_key",
            http_transport=mock_transport(lambda _req: httpx2.Response(200, json={"id": "msg_123"})),
        )
        backend = ResendBackend(config=config)
        count = await backend.send_messages(
            [EmailMessage(subject="Test", body="Body", from_email="s@example.com", to=["r@example.com"])]
        )
        assert count == 1

    async def test_resend_rate_limit() -> None:
        config = ResendConfig(
            api_key="re_test_key",
            http_transport=mock_transport(lambda _req: httpx2.Response(429, headers={"Retry-After": "60"})),
        )
        backend = ResendBackend(config=config)
        with pytest.raises(EmailRateLimitError) as exc_info:
            await backend.send_messages([EmailMessage(subject="Test", body="Body", to=["r@example.com"])])
        assert exc_info.value.retry_after == 60

Mailpit Integration
-------------------

`Mailpit <https://github.com/axllent/mailpit>`_ provides a local SMTP server (port ``1025``) with a web UI and REST API (port ``8025``).

.. code-block:: bash

    make start-mail
    make stop-mail
    make mail-logs

Configure :class:`~litestar_email.config.EmailConfig` by passing :class:`~litestar_email.config.SMTPConfig` as ``backend``:

.. code-block:: python

    import pytest
    from litestar_email import EmailConfig, EmailMessage, SMTPConfig
    from tools.mailpit import MailpitContainer

    @pytest.fixture(scope="session")
    def mailpit() -> MailpitContainer:
        container = MailpitContainer()
        if not container.is_available:
            pytest.skip("Docker/Podman not available")
        container.start()
        yield container
        container.stop()

    @pytest.fixture
    def email_config(mailpit: MailpitContainer) -> EmailConfig:
        return EmailConfig(
            backend=SMTPConfig(host=mailpit.smtp_host, port=mailpit.smtp_port),
            from_email="test@example.com",
        )

    async def test_smtp_sends_email(email_config: EmailConfig, mailpit: MailpitContainer) -> None:
        mailpit.clear_messages()
        async with email_config.provide_service() as mailer:
            count = await mailer.send_message(
                EmailMessage(subject="Integration Test", body="Hello Mailpit", to=["recipient@example.com"])
            )
        assert count == 1
        messages = mailpit.get_messages()
        assert len(messages) == 1
        assert messages[0]["Subject"] == "Integration Test"
