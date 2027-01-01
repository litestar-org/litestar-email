Optional Extensions
===================

Every subpackage under ``litestar_email.extensions`` is strictly optional, never imported by base ``litestar_email``, and backed by its own install extra. When an optional dependency is absent, calling the extension raises :class:`~litestar_email.exceptions.MissingDependencyError` with install instructions.

Message Serialization
---------------------

Base :class:`~litestar_email.message.EmailMessage` and :class:`~litestar_email.message.EmailMultiAlternatives` include stdlib-only JSON-safe serialization helpers for any task queue or outbox table:

.. code-block:: python

    from litestar_email import EmailMultiAlternatives

    message = EmailMultiAlternatives(
        subject="Invoice",
        body="Attached.",
        html_body="<p>Attached.</p>",
        to=["billing@example.com"],
        attachments=[("invoice.pdf", b"%PDF-1.7", "application/pdf")],
    )

    payload = message.to_dict()
    restored = EmailMultiAlternatives.from_dict(payload)

Binary attachments are base64-encoded automatically in ``to_dict()`` and decoded in ``from_dict()``.

Integrating an external DI container
------------------------------------

``litestar-email`` does not ship adapters for specific third-party dependency injection libraries. Wire it into any async DI container using :meth:`EmailConfig.provide_service() <litestar_email.config.EmailConfig.provide_service>`:

- Register :class:`~litestar_email.config.EmailConfig` (and optionally :class:`~litestar_email.templates.TemplateRenderer`) at application scope.
- Register :class:`~litestar_email.service.EmailService` at request or handler scope as an async generator or async context manager wrapping ``config.provide_service()``. The backend opens lazily on the first non-empty send and closes when the scope exits.
- To reuse the instance attached to a Litestar app, read ``app.state[config.email_service_state_key]`` or ``app.plugins.get(EmailPlugin).config``.
- :class:`~litestar_email.plugin.EmailPlugin` preserves existing entries in ``app_config.dependencies``, ``app_config.signature_namespace``, and ``app_config.state``, so caller-registered bindings remain in place.

.. code-block:: python

    from collections.abc import AsyncGenerator
    from pathlib import Path

    from litestar_email import EmailConfig, EmailService, TemplateRenderer

    config = EmailConfig(backend="console", from_email="noreply@example.com")
    renderer = TemplateRenderer(Path("templates"))


    async def provide_mailer(email_config: EmailConfig) -> AsyncGenerator[EmailService, None]:
        """Yield a request- or handler-scoped EmailService for your container."""
        async with email_config.provide_service() as mailer:
            yield mailer

Litestar Queues (``[queues]``)
------------------------------

.. code-block:: bash

    pip install "litestar-email[queues]"

:func:`~litestar_email.extensions.queues.create_send_email_task` registers a ``litestar-queues`` ``@task`` on queue ``"emails"`` with exponential retry backoff (``initial_delay=2.0``, ``multiplier=2.0``, ``max_delay=120.0``). :class:`~litestar_email.exceptions.EmailAuthenticationError` is converted to ``litestar_queues.NonRetryableError`` so bad credentials stop retrying immediately.

.. code-block:: python

    from litestar_email import EmailConfig, EmailMessage
    from litestar_email.extensions.queues import create_send_email_task, enqueue_email

    config = EmailConfig(backend="console", from_email="noreply@example.com")
    send_email_task = create_send_email_task(config, retries=3)

    await enqueue_email(
        send_email_task,
        EmailMessage(subject="Welcome", body="Hello!", to=["user@example.com"]),
        key="welcome:user@example.com",
    )

Litestar Security (``[security]``)
----------------------------------

.. code-block:: bash

    pip install "litestar-email[security]"

:class:`~litestar_email.extensions.security.SecurityEmailDispatcher` adapts ``litestar_security.accounts.NotificationCommand`` objects onto :class:`~litestar_email.templates.TemplateRenderer` and either direct :class:`~litestar_email.service.EmailService` delivery or an async ``enqueue`` hook:

.. code-block:: python

    from pathlib import Path
    from litestar_email import EmailConfig, TemplateRenderer
    from litestar_email.extensions.security import SecurityEmailDispatcher

    renderer = TemplateRenderer(
        Path("templates"),
        aliases={
            "local.verify": "email-verification",
            "local.recovery": "password-reset",
        },
        url_keys={"VERIFICATION_URL"},
    )

    dispatcher = SecurityEmailDispatcher(
        renderer,
        enqueue=lambda msg: enqueue_email(send_email_task, msg),
        url_builders={"local.verify": lambda cmd: f"{cmd.return_url}?token={cmd.token}"},
    )

    await dispatcher.dispatch(notification_command)
