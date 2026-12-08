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

Dishka DI (``[dishka]``)
------------------------

.. code-block:: bash

    pip install "litestar-email[dishka]"

:class:`~litestar_email.extensions.dishka.EmailProvider` registers:

- :class:`~litestar_email.config.EmailConfig` at ``Scope.APP``
- :class:`~litestar_email.service.EmailService` at ``Scope.REQUEST`` (async generator with lazy backend open and request-end close)
- Optional :class:`~litestar_email.templates.TemplateRenderer` at ``Scope.APP`` when passed via ``renderer=``

.. code-block:: python

    from pathlib import Path
    from dishka import make_async_container
    from litestar_email import EmailConfig, TemplateRenderer
    from litestar_email.extensions.dishka import EmailProvider

    container = make_async_container(
        EmailProvider(
            EmailConfig(backend="console", from_email="noreply@example.com"),
            renderer=TemplateRenderer(Path("templates")),
        )
    )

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
