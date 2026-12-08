Changelog
=========

0.5.1 (2026-12-08)
------------------

Changed
^^^^^^^

- Subclass :class:`litestar.plugins.InitPlugin` instead of deprecated ``InitPluginProtocol`` on :class:`~litestar_email.plugin.EmailPlugin`.
- Register :class:`~litestar_email.templates.TemplateRenderer` in :attr:`EmailConfig.signature_namespace <litestar_email.config.EmailConfig.signature_namespace>`.
- Update Litestar route handler examples, docstrings, and plugin tests to explicit ``FromPath`` and ``NamedDependency[EmailService]`` markers for warning-free Litestar ``>=2.24.0`` usage.

Fixed
^^^^^

- Fix the event-listener example in :class:`~litestar_email.plugin.EmailPlugin`'s docstring to include ``request: Request`` and open a managed service inside the listener with ``async with config.provide_service()``.

0.5.0 (2026-12-08)
------------------

Breaking Changes
^^^^^^^^^^^^^^^^

- Drop Python 3.10 support; require Python ``>=3.11`` (tested on Python 3.11 through 3.15) (`#55 <https://github.com/litestar-org/litestar-email/pull/55>`_).
- Raise minimum ``litestar`` dependency from ``>=2.0.0`` to ``>=2.24.0`` (`#55 <https://github.com/litestar-org/litestar-email/pull/55>`_).
- Replace legacy ``httpx`` transport with ``httpx2`` without alias shims: remove ``litestar_email.transports.httpx``, ``HttpxTransport``, ``HttpxResponse``, ``ensure_httpx()``, and the ``[httpx]`` extra; add ``Httpx2Transport``, ``Httpx2Response``, ``ensure_httpx2()``, and the ``[httpx2]`` extra with default ``http_transport="httpx2"`` (`#55 <https://github.com/litestar-org/litestar-email/pull/55>`_). Passing ``http_transport="httpx"`` now raises ``ValueError``. Because Litestar 2.x bundles legacy ``httpx`` rather than ``httpx2``, install ``litestar-email[httpx2]`` (or ``litestar-email[aiohttp]``) when using HTTP API backends (``resend``, ``sendgrid``, ``mailgun``, ``ses``, or ``gmail``).
- Map HTTP ``401`` and ``403`` responses across ``ResendBackend``, ``SendGridBackend``, ``MailgunBackend``, ``SESBackend``, and ``GmailBackend`` to :class:`~litestar_email.exceptions.EmailAuthenticationError` and always propagate authentication and rate-limit errors even when ``fail_silently=True``. Direct ``EmailDeliveryError`` messages now report ``"<Provider> API error: <status> - <detail>"`` without outer wrapping (`#55 <https://github.com/litestar-org/litestar-email/pull/55>`_).
- Validate ``http_transport="aiohttp"`` availability at backend ``__init__`` time instead of waiting until ``open()``, and execute ``aiohttp`` requests inside ``async with session.post(...)`` (tests mocking ``session.post`` must return an async context manager) (`#55 <https://github.com/litestar-org/litestar-email/pull/55>`_).

Added
^^^^^

- :class:`~litestar_email.backends.file.FileBackend` and :class:`~litestar_email.config.FileConfig` writing unique RFC 5322 ``.eml`` and console-style ``.txt`` files using ``anyio.to_thread.run_sync`` and exclusive creation (`#24 <https://github.com/litestar-org/litestar-email/pull/24>`_).
- :class:`~litestar_email.backends.gmail.GmailBackend` and :class:`~litestar_email.config.GmailConfig` supporting static OAuth2 tokens, sync/async ``token_provider`` callables, Google ADC with optional Workspace domain-wide delegation (``[google]`` extra), and draft creation (``create_draft=True``).
- :class:`~litestar_email.config.SMTPConfig` options ``local_hostname``, ``validate_certs``, and ``oauth2_token_provider`` for SASL ``XOAUTH2`` and Google Workspace SMTP relay setups.
- :class:`~litestar_email.backends.ses.SESBackend` automatic ``Content.Raw`` RFC 5322 MIME delivery for messages with attachments or custom headers, plus ``SESConfig.endpoint_url`` for custom/emulator endpoints.
- :class:`~litestar_email.templates.TemplateRenderer` and :func:`~litestar_email.templates.html_to_text` for cached, HTML-escaped templates with URL scheme validation, aliases, and plain-text fallbacks.
- :meth:`EmailMessage.to_dict() <litestar_email.message.EmailMessage.to_dict>` and :meth:`EmailMessage.from_dict() <litestar_email.message.EmailMessage.from_dict>` (including base64-encoded binary attachments and ``EmailMultiAlternatives`` round-tripping).
- ``EmailConfig.enabled`` toggle to turn delivery into a no-op without opening backend connections.
- Optional ``litestar_email.typing`` facade and ``litestar_email.extensions`` subpackages: ``dishka`` (:class:`~litestar_email.extensions.dishka.EmailProvider`), ``queues`` (:func:`~litestar_email.extensions.queues.create_send_email_task`, :func:`~litestar_email.extensions.queues.enqueue_email`), and ``security`` (:class:`~litestar_email.extensions.security.SecurityEmailDispatcher`).
- ``litestar_email.__metadata__`` exporting ``__project__`` and ``__version__``.
- ``LICENSE`` populated with the MIT license text.

Changed
^^^^^^^

- Add Python 3.14 and 3.15 support (`#50 <https://github.com/litestar-org/litestar-email/pull/50>`_).
- Open backend connections lazily on the first non-empty send inside ``EmailService`` async contexts so requests that inject ``mailer`` without sending perform no network handshake.
- Extract shared MIME builder, RFC 9110 ``Retry-After`` parsing, and ``_HTTPAPIBackend`` base class across Resend, SendGrid, Mailgun, SES, and Gmail backends.
- Switch Sphinx documentation theme to Shibuya (``amber`` accent) with official ``litestar-email`` branding assets and add ``docs/changelog.rst``.
- Pin GitHub Actions workflows to commit SHAs, switch ``pr-title.yml`` to ``pull_request``, add ``zizmor`` workflow checks and ``prek`` hooks, and update ``actions/setup-python`` from v6 to v7 (`#37 <https://github.com/litestar-org/litestar-email/pull/37>`_).
- Upgrade locked dependencies and remove ``typing_extensions`` runtime dependency.

Fixed
^^^^^

- Register an async-generator DI provider on :class:`~litestar_email.config.EmailConfig` so Litestar injects :class:`~litestar_email.service.EmailService` instead of ``AsyncServiceProvider`` (`#40 <https://github.com/litestar-org/litestar-email/issues/40>`_, `#51 <https://github.com/litestar-org/litestar-email/pull/51>`_).
- Close half-open SMTP sockets when ``starttls()``, ``login()``, or ``XOAUTH2`` fails, and short-circuit ``SMTPBackend.send_messages()`` when ``open()`` suppresses a failure under ``fail_silently=True``.
- Pre-read ``aiohttp`` responses inside ``async with session.post(...)`` to release pooled connections immediately, and encode HTTP Basic Auth headers directly to avoid ``aiohttp.BasicAuth`` deprecation warnings.
- Map HTTP ``401`` and ``403`` responses across all HTTP API backends to :class:`~litestar_email.exceptions.EmailAuthenticationError` and handle missing ``botocore`` credentials cleanly in ``SESBackend``.
- Preserve attachment ``content_type`` in ``ResendBackend``, emit ``reply_to_list`` for multiple reply-to addresses in ``SendGridBackend``, and comma-join ``h:Reply-To`` in ``MailgunBackend``.
- Avoid duplicate ``text/html`` entries on :class:`~litestar_email.message.EmailMultiAlternatives` and default ``EmailMessage.body`` to ``""``.
- Export ``ensure_botocore`` from ``litestar_email.utils``, fix :class:`~litestar_email.exceptions.MissingDependencyError` to show ``pip install <package>`` instead of ``pip install <extra>`` for standalone installs, and honor ``fail_silently`` in ``ConsoleBackend`` (`#55 <https://github.com/litestar-org/litestar-email/pull/55>`_).

0.4.0 (2026-05-03)
------------------

- Add Amazon SES API v2 backend with SigV4 signing (`v0.4.0 release <https://github.com/litestar-org/litestar-email/releases/tag/v0.4.0>`_).

0.3.0 (2026-01-07)
------------------

- Add Mailgun backend and pluggable HTTP transport layer (`v0.3.0 release <https://github.com/litestar-org/litestar-email/releases/tag/v0.3.0>`_).

0.2.0 (2026-01-04)
------------------

- Add Resend and SendGrid API backends (`v0.2.0 release <https://github.com/litestar-org/litestar-email/releases/tag/v0.2.0>`_).

0.1.0 (2026-01-04)
------------------

- Initial release with ``EmailPlugin``, ``EmailService``, ``SMTPBackend``, ``ConsoleBackend``, and ``InMemoryBackend`` (`v0.1.0 release <https://github.com/litestar-org/litestar-email/releases/tag/v0.1.0>`_).
