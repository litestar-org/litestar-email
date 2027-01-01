Quickstart
==========

This guide walks through installing ``litestar-email`` (Python 3.11+, Litestar ``>=2.25.0``) and sending your first email.

Installation
------------

.. tab-set::
   :sync-group: pkg

   .. tab-item:: uv
      :sync: uv

      .. code-block:: bash

         uv add litestar-email

   .. tab-item:: pip
      :sync: pip

      .. code-block:: bash

         pip install litestar-email

   .. tab-item:: pdm
      :sync: pdm

      .. code-block:: bash

         pdm add litestar-email

   .. tab-item:: poetry
      :sync: poetry

      .. code-block:: bash

         poetry add litestar-email

Install optional extras for the transports, backends, and integrations you use:

+--------------+--------------------------------------+--------------------------------------------------+
| Extra        | Packages                             | Purpose                                          |
+==============+======================================+==================================================+
| ``httpx``    | ``httpx>=0.29``                      | Default HTTP transport for API backends          |
+--------------+--------------------------------------+--------------------------------------------------+
| ``httpx2``   | ``httpx2>=2.13.1``                   | Alternative HTTP transport for API backends      |
+--------------+--------------------------------------+--------------------------------------------------+
| ``aiohttp``  | ``aiohttp>=3.9.0``                   | Alternative HTTP transport for API backends      |
+--------------+--------------------------------------+--------------------------------------------------+
| ``smtp``     | ``aiosmtplib>=3.0.0``                | Async SMTP backend (STARTTLS, SSL, ``XOAUTH2``)  |
+--------------+--------------------------------------+--------------------------------------------------+
| ``ses``      | ``botocore>=1.31.0``                 | Amazon SES API v2 with SigV4 signing             |
+--------------+--------------------------------------+--------------------------------------------------+
| ``google``   | ``google-auth[requests]>=2.22.0``    | Google ADC and Workspace delegation for Gmail    |
+--------------+--------------------------------------+--------------------------------------------------+
| ``queues``   | ``litestar-queues>=0.21.0``          | Optional ``litestar-queues`` task helpers        |
+--------------+--------------------------------------+--------------------------------------------------+
| ``security`` | ``litestar-security>=0.13.0``        | Optional ``litestar-security`` dispatcher        |
+--------------+--------------------------------------+--------------------------------------------------+
| ``all``      | All optional extras above            | Full development / multi-provider install        |
+--------------+--------------------------------------+--------------------------------------------------+

.. tab-set::
   :sync-group: pkg

   .. tab-item:: uv
      :sync: uv

      .. code-block:: bash

         uv add "litestar-email[smtp,httpx]"

   .. tab-item:: pip
      :sync: pip

      .. code-block:: bash

         pip install "litestar-email[smtp,httpx]"

   .. tab-item:: pdm
      :sync: pdm

      .. code-block:: bash

         pdm add "litestar-email[smtp,httpx]"

   .. tab-item:: poetry
      :sync: poetry

      .. code-block:: bash

         poetry add "litestar-email[smtp,httpx]"

Basic Setup
-----------

Register :class:`~litestar_email.plugin.EmailPlugin` on your Litestar application:

.. code-block:: python

    from litestar import Litestar
    from litestar_email import EmailConfig, EmailPlugin

    config = EmailConfig(
        backend="console",
        from_email="noreply@example.com",
        from_name="My App",
    )

    app = Litestar(plugins=[EmailPlugin(config=config)])

Set ``enabled=False`` on :class:`~litestar_email.config.EmailConfig` to turn all sends into no-ops returning ``0`` without opening any backend connection.

Sending Emails
--------------

.. code-block:: python

    from litestar_email import EmailMessage

    message = EmailMessage(
        subject="Welcome",
        body="Thanks for signing up.",
        to=["user@example.com"],
    )

    async with config.provide_service() as mailer:
        await mailer.send_message(message)

When ``message.from_email`` is omitted, the service applies ``config.from_email`` and ``config.from_name``.

Inside ``async with config.provide_service() as mailer:`` (and inside per-request Litestar DI), the backend connection opens lazily on the first non-empty send, stays open for subsequent sends in that block, and closes on exit.

HTML Emails
-----------

Use :class:`~litestar_email.message.EmailMultiAlternatives` for multipart plain-text and HTML emails (``body`` defaults to ``""`` when sending HTML-only content):

.. code-block:: python

    from litestar_email import EmailMultiAlternatives

    message = EmailMultiAlternatives(
        subject="Welcome",
        body="Thanks for signing up.",
        html_body="<h1>Welcome</h1><p>Thanks for signing up.</p>",
        to=["user@example.com"],
    )

Dependency Injection
--------------------

The plugin registers a handler-scoped async-generator ``mailer`` dependency for route handlers and controller methods on Litestar ``2.25+`` and ``3.0``:

.. code-block:: python

    from litestar import get
    from litestar.di import NamedDependency
    from litestar.params import FromPath
    from litestar_email import EmailMessage, EmailService

    @get("/welcome/{email:str}")
    async def send_welcome(email: FromPath[str], mailer: NamedDependency[EmailService]) -> dict[str, str]:
        await mailer.send_message(
            EmailMessage(
                subject="Welcome",
                body="Thanks for signing up.",
                to=[email],
            )
        )
        return {"status": "sent"}

On Litestar ``3.0+``, the plugin also registers a matching typed binding that delegates to the named provider:

.. code-block:: python

    from litestar import get
    from litestar.di import TypeDependency
    from litestar.params import FromPath
    from litestar_email import EmailMessage, EmailService

    @get("/welcome/{email:str}")
    async def send_welcome(email: FromPath[str], mailer: TypeDependency[EmailService]) -> dict[str, str]:
        await mailer.send_message(
            EmailMessage(subject="Welcome", body="Thanks for signing up.", to=[email])
        )
        return {"status": "sent"}

Injecting both markers in one handler shares the same :class:`~litestar_email.service.EmailService` instance, and overriding ``email_service_dependency_key`` overrides both. Requests that inject ``mailer`` without calling ``send_message()`` or ``send_messages()`` never open a network connection.

:class:`~litestar_email.plugin.EmailPlugin` preserves existing entries in ``app_config.dependencies``, ``app_config.signature_namespace``, and ``app_config.state``. When registering multiple plugin instances, give each :class:`~litestar_email.config.EmailConfig` distinct ``email_service_dependency_key`` and ``email_service_state_key`` values.

Events and Listeners
--------------------

Litestar event listeners run outside the request lifecycle. Pass ``config`` or create a managed service inside the listener:

.. code-block:: python

    from litestar import Litestar, Request, get
    from litestar.events import listener
    from litestar.params import FromPath
    from litestar_email import EmailConfig, EmailMessage, EmailPlugin, SMTPConfig

    config = EmailConfig(
        backend=SMTPConfig(host="localhost", port=1025),
        from_email="noreply@example.com",
        from_name="My App",
    )

    @get("/register/{email:str}")
    async def register(email: FromPath[str], request: Request) -> dict[str, str]:
        request.app.emit("user.registered", email)
        return {"status": "queued"}

    @listener("user.registered")
    async def on_user_registered(email: str) -> None:
        async with config.provide_service() as mailer:
            await mailer.send_message(
                EmailMessage(subject="Welcome", body="Thanks for signing up.", to=[email]),
            )

    app = Litestar(
        plugins=[EmailPlugin(config=config)],
        listeners=[on_user_registered],
    )

Attachments
-----------

.. code-block:: python

    message = EmailMessage(
        subject="Your Report",
        body="Please find your report attached.",
        to=["user@example.com"],
    )
    message.attach(
        filename="report.pdf",
        content=pdf_bytes,
        mimetype="application/pdf",
    )

Next Steps
----------

- :doc:`backends` — Configure local and production backends
- :doc:`templates` — Render HTML templates with automatic plain-text fallback
- :doc:`extensions` — External DI containers, ``litestar-queues``, and ``litestar-security`` integrations
- :doc:`testing` — Test delivery with ``InMemoryBackend``, ``FileBackend``, Mailpit, and ``httpx.MockTransport``
