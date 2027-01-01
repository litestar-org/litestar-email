Email Backends
==============

``litestar-email`` provides pluggable async backends for local development, testing, and production delivery. Most applications should interact with :class:`~litestar_email.service.EmailService` via DI or :meth:`EmailConfig.provide_service() <litestar_email.config.EmailConfig.provide_service>`.

Available Backends
------------------

+--------------+--------------------+---------------------------------+-----------------------------------------------+
| Backend      | Config Class       | Optional Extra                  | Use Case                                      |
+==============+====================+=================================+===============================================+
| ``console``  | None               | None                            | Local development (prints to stream/stdout)   |
+--------------+--------------------+---------------------------------+-----------------------------------------------+
| ``memory``   | None               | None                            | Unit testing (in-memory class outbox)         |
+--------------+--------------------+---------------------------------+-----------------------------------------------+
| ``file``     | ``FileConfig``     | None                            | Local development (``.eml`` / ``.txt`` files) |
+--------------+--------------------+---------------------------------+-----------------------------------------------+
| ``smtp``     | ``SMTPConfig``     | ``smtp``                        | SMTP servers, Workspace relay, ``XOAUTH2``    |
+--------------+--------------------+---------------------------------+-----------------------------------------------+
| ``gmail``    | ``GmailConfig``    | HTTP extra, optional ``google`` | Gmail REST API v1 (send or create drafts)     |
+--------------+--------------------+---------------------------------+-----------------------------------------------+
| ``resend``   | ``ResendConfig``   | HTTP extra                      | Resend HTTP API                               |
+--------------+--------------------+---------------------------------+-----------------------------------------------+
| ``sendgrid`` | ``SendGridConfig`` | HTTP extra                      | SendGrid v3 HTTP API                          |
+--------------+--------------------+---------------------------------+-----------------------------------------------+
| ``mailgun``  | ``MailgunConfig``  | HTTP extra                      | Mailgun HTTP API (US and EU regions)          |
+--------------+--------------------+---------------------------------+-----------------------------------------------+
| ``ses``      | ``SESConfig``      | ``ses`` + HTTP extra            | Amazon SES API v2 (Simple and Raw MIME)       |
+--------------+--------------------+---------------------------------+-----------------------------------------------+

.. note::

   "HTTP extra" means one of ``httpx``, ``httpx2``, or ``aiohttp``. HTTP API backends default to ``http_transport="httpx"`` (install ``litestar-email[httpx]``). Pass ``http_transport="httpx2"`` with ``litestar-email[httpx2]``, ``http_transport="aiohttp"`` with ``litestar-email[aiohttp]``, or supply a custom :class:`~litestar_email.transports.base.HTTPTransport` subclass.

   ``httpx`` verifies TLS with the bundled ``certifi`` certificates, while ``httpx2`` uses the operating system trust store. If your endpoint uses a private certificate authority, set ``SSL_CERT_FILE`` or ``SSL_CERT_DIR``, or select ``http_transport="httpx2"``.

   Any response outside ``2xx`` counts as a failed send, and redirects are not followed. Set endpoint URLs to their final address.

File Backend
------------

:class:`~litestar_email.backends.file.FileBackend` writes each message to a unique file under ``FileConfig.path`` using UTC microsecond timestamps, slugified subjects, and exclusive file creation so concurrent calls never overwrite an existing file.

.. code-block:: python

    from litestar_email import EmailConfig, FileConfig

    config = EmailConfig(
        backend=FileConfig(path="./emails", format="eml"),
        from_email="noreply@example.com",
    )

- ``format="eml"`` (default): Writes RFC 5322 MIME files suitable for opening directly in desktop mail clients.
- ``format="text"``: Writes console-style ``.txt`` dumps matching :class:`~litestar_email.backends.console.ConsoleBackend`.

SMTP Backend
------------

:class:`~litestar_email.backends.smtp.SMTPBackend` wraps `aiosmtplib <https://aiosmtplib.readthedocs.io/>`_ with STARTTLS, implicit SSL, password login, custom EHLO hostnames, certificate validation control, and SASL ``XOAUTH2``.

.. code-block:: bash

    pip install "litestar-email[smtp]"

.. code-block:: python

    from litestar_email import EmailConfig, SMTPConfig

    starttls_config = EmailConfig(
        backend=SMTPConfig(
            host="smtp.example.com",
            port=587,
            username="user@example.com",
            password="your-password",
            use_tls=True,
        ),
        from_email="noreply@example.com",
    )

    ssl_config = EmailConfig(
        backend=SMTPConfig(
            host="smtp.example.com",
            port=465,
            username="user@example.com",
            password="your-password",
            use_ssl=True,
        ),
        from_email="noreply@example.com",
    )

Google Cloud & Workspace SMTP Relay
^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^

Google Cloud blocks outbound TCP port 25 by default on Compute Engine, GKE, and Cloud Run. Use port ``587`` (STARTTLS) or port ``465`` (implicit SSL), or use an HTTPS API backend such as Gmail, Resend, SendGrid, Mailgun, or SES.

For Google Workspace SMTP Relay with IP allowlisting or SMTP authentication, pass ``local_hostname`` if your relay requires an explicit EHLO domain:

.. code-block:: python

    config = EmailConfig(
        backend=SMTPConfig(
            host="smtp-relay.gmail.com",
            port=587,
            use_tls=True,
            local_hostname="mail.yourdomain.com",
        ),
        from_email="noreply@yourdomain.com",
    )

For OAuth2 SMTP servers (such as Gmail ``smtp.gmail.com:587`` or Microsoft 365), supply a synchronous or asynchronous ``oauth2_token_provider``. Synchronous callables run on the event loop and must stay non-blocking:

.. code-block:: python

    async def fetch_token() -> str:
        return await token_store.get_access_token()

    config = EmailConfig(
        backend=SMTPConfig(
            host="smtp.gmail.com",
            port=587,
            username="sender@yourdomain.com",
            use_tls=True,
            oauth2_token_provider=fetch_token,
        ),
        from_email="sender@yourdomain.com",
    )

SMTPConfig Options
^^^^^^^^^^^^^^^^^^

+---------------------------+------------------------+-----------+---------------------------------------------+
| Option                    | Type                   | Default   | Description                                 |
+===========================+========================+===========+=============================================+
| ``host``                  | ``str``                | localhost | SMTP server hostname                        |
+---------------------------+------------------------+-----------+---------------------------------------------+
| ``port``                  | ``int``                | ``25``    | SMTP server port                            |
+---------------------------+------------------------+-----------+---------------------------------------------+
| ``username``              | ``str | None``         | ``None``  | Username for LOGIN or ``XOAUTH2``           |
+---------------------------+------------------------+-----------+---------------------------------------------+
| ``password``              | ``str | None``         | ``None``  | Password for LOGIN                          |
+---------------------------+------------------------+-----------+---------------------------------------------+
| ``use_tls``               | ``bool``               | ``False`` | Upgrade connection via STARTTLS             |
+---------------------------+------------------------+-----------+---------------------------------------------+
| ``use_ssl``               | ``bool``               | ``False`` | Use implicit SSL/TLS (port 465)             |
+---------------------------+------------------------+-----------+---------------------------------------------+
| ``timeout``               | ``int``                | ``30``    | Connection timeout in seconds               |
+---------------------------+------------------------+-----------+---------------------------------------------+
| ``local_hostname``        | ``str | None``         | ``None``  | Optional EHLO/HELO client hostname          |
+---------------------------+------------------------+-----------+---------------------------------------------+
| ``validate_certs``        | ``bool``               | ``True``  | Verify TLS server certificates              |
+---------------------------+------------------------+-----------+---------------------------------------------+
| ``oauth2_token_provider`` | ``TokenProvider|None`` | ``None``  | Sync/async callable returning bearer token  |
+---------------------------+------------------------+-----------+---------------------------------------------+

Gmail REST API Backend
----------------------

:class:`~litestar_email.backends.gmail.GmailBackend` sends RFC 5322 MIME messages over HTTPS via the Gmail REST API v1 (or creates drafts when ``create_draft=True``). It resolves OAuth2 bearer tokens in order:

1. Static ``access_token`` (no ``google-auth`` required). Passing ``""`` raises :class:`~litestar_email.exceptions.EmailAuthenticationError` instead of falling through to ADC.
2. Sync or async ``token_provider`` callable (no ``google-auth`` required). Synchronous ``TokenProvider`` callables execute on the event loop and must not perform blocking I/O; use an ``async def`` provider for network or disk calls.
3. Google Application Default Credentials via ``google-auth`` (install ``litestar-email[google]``), with optional Workspace domain-wide delegation via ``delegated_user``.

.. code-block:: bash

    pip install "litestar-email[httpx,google]"

.. code-block:: python

    from litestar_email import EmailConfig, GmailConfig

    # Static token or dynamic token_provider
    config = EmailConfig(
        backend=GmailConfig(token_provider=fetch_user_oauth_token),
        from_email="sender@yourdomain.com",
    )

    # Google Workspace domain-wide delegation via ADC
    adc_config = EmailConfig(
        backend=GmailConfig(
            delegated_user="notifications@yourdomain.com",
            create_draft=False,
        ),
        from_email="notifications@yourdomain.com",
    )

Resend Backend
--------------

:class:`~litestar_email.backends.resend.ResendBackend` sends messages via the `Resend HTTP API <https://resend.com/>`_, including attachment ``content_type``, custom headers, HTML alternatives, and single or multiple ``reply_to`` addresses. Set ``api_url`` to route requests to a custom base URL or local email mock instead of ``https://api.resend.com``. Leaving it as ``None`` or ``""`` sends to the live API.

.. code-block:: python

    from litestar_email import EmailConfig, ResendConfig

    config = EmailConfig(
        backend=ResendConfig(api_key="re_xxxxxxxxxxxxxxxxxxxxxxxxxx"),
        from_email="noreply@yourdomain.com",
    )

SendGrid Backend
----------------

:class:`~litestar_email.backends.sendgrid.SendGridBackend` sends messages via the `SendGrid v3 API <https://sendgrid.com/>`_. Single ``reply_to`` values map to ``reply_to``; multiple entries automatically map to ``reply_to_list``. Set ``api_url`` to route requests to a custom base URL or local email mock instead of ``https://api.sendgrid.com``. Leaving it as ``None`` or ``""`` sends to the live API.

.. code-block:: python

    from litestar_email import EmailConfig, SendGridConfig

    config = EmailConfig(
        backend=SendGridConfig(api_key="SG.xxxxxxxxxxxxxxxxxxxxxxxxxx"),
        from_email="noreply@yourdomain.com",
    )

Mailgun Backend
---------------

:class:`~litestar_email.backends.mailgun.MailgunBackend` delivers multipart form-data via the `Mailgun HTTP API <https://mailgun.com/>`_ for US (``region="us"``) and EU (``region="eu"``) endpoints. Custom headers are prefixed with ``h:`` and multiple ``reply_to`` addresses are comma-joined in ``h:Reply-To``. Set ``api_url`` to override the regional base URL with a custom endpoint or local email mock. Leaving it as ``None`` or ``""`` sends to the live regional API.

.. code-block:: python

    from litestar_email import EmailConfig, MailgunConfig

    config = EmailConfig(
        backend=MailgunConfig(
            api_key="key-xxxxxxxxxxxxxxxxxxxxxxxxxx",
            domain="mg.yourdomain.com",
            region="eu",
        ),
        from_email="noreply@yourdomain.com",
    )

Amazon SES Backend
------------------

:class:`~litestar_email.backends.ses.SESBackend` sends via `Amazon SES API v2 <https://docs.aws.amazon.com/ses/latest/APIReference-V2/API_SendEmail.html>`_ with AWS Signature Version 4 (SigV4) signing. Payloads are JSON-encoded once via ``msgspec.json.encode`` so signed bytes match the transmitted wire bytes.

- Messages without attachments or custom headers use ``Content.Simple``.
- Messages with attachments or custom headers automatically switch to ``Content.Raw`` RFC 5322 MIME (omitting the ``Bcc`` header while passing BCC addresses in ``Destination.BccAddresses``).
- Set ``endpoint_url`` to target a custom endpoint or local AWS emulator.

.. code-block:: bash

    pip install "litestar-email[ses,httpx]"

.. code-block:: python

    from litestar_email import EmailConfig, SESConfig

    config = EmailConfig(
        backend=SESConfig(
            region="us-east-1",
            endpoint_url="http://localhost:4566",
        ),
        from_email="noreply@yourdomain.com",
    )

Error Handling
--------------

Backends map authentication, throttling, and delivery errors consistently:

- ``429`` raises :class:`~litestar_email.exceptions.EmailRateLimitError` with ``retry_after`` parsed from integer seconds, float seconds, or RFC 9110 HTTP-date headers (non-finite values such as ``inf`` and ``nan`` return ``None``).
- HTTP ``401``/``403`` responses and SMTP authentication failures in :meth:`SMTPBackend.open() <litestar_email.backends.smtp.SMTPBackend.open>` and :meth:`SMTPBackend.send_messages() <litestar_email.backends.smtp.SMTPBackend.send_messages>` raise :class:`~litestar_email.exceptions.EmailAuthenticationError` even when ``fail_silently=True``.
- Other ``4xx`` and ``5xx`` statuses raise :class:`~litestar_email.exceptions.EmailDeliveryError` (logged and suppressed when ``fail_silently=True``).
- Transport timeouts and I/O failures raise :class:`~litestar_email.exceptions.EmailConnectionError`.

.. code-block:: python

    import asyncio
    from litestar_email.exceptions import (
        EmailAuthenticationError,
        EmailConnectionError,
        EmailDeliveryError,
        EmailRateLimitError,
    )

    try:
        await mailer.send_message(message)
    except EmailRateLimitError as exc:
        await asyncio.sleep(exc.retry_after or 60)
    except EmailAuthenticationError:
        raise
    except EmailConnectionError as exc:
        logger.warning("Transient transport failure: %s", exc)
    except EmailDeliveryError as exc:
        logger.error("Email delivery failed: %s", exc)

Custom Backends
---------------

Subclass :class:`~litestar_email.backends.base.BaseEmailBackend` and decorate with :func:`~litestar_email.backends.factory.email_backend`:

.. code-block:: python

    from litestar_email.backends import BaseEmailBackend, email_backend
    from litestar_email.message import EmailMessage

    @email_backend("custom")
    class CustomBackend(BaseEmailBackend):
        __slots__ = ()

        async def send_messages(self, messages: list[EmailMessage]) -> int:
            return len(messages)
