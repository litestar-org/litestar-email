Changelog
=========

0.6.0 (2027-01-01)
------------------

Breaking Changes
^^^^^^^^^^^^^^^^

- Change the default HTTP transport on API backend configs (:class:`~litestar_email.config.ResendConfig`, :class:`~litestar_email.config.SendGridConfig`, :class:`~litestar_email.config.MailgunConfig`, :class:`~litestar_email.config.SESConfig`, and :class:`~litestar_email.config.GmailConfig`) and :func:`~litestar_email.transports.get_transport` from ``"httpx2"`` to ``"httpx"`` (matching Litestar 3's ``httpx>=0.29`` return). ``httpx2`` remains supported as an opt-in extra (``litestar-email[httpx2]`` with ``http_transport="httpx2"``); callers on ``0.5.0`` or ``0.5.1`` who only installed ``[httpx2]`` and relied on the default should install ``litestar-email[httpx]`` or pass ``http_transport="httpx2"``. ``httpx`` verifies TLS with the bundled ``certifi`` certificates instead of the operating system trust store, so endpoints behind a private certificate authority need ``SSL_CERT_FILE`` or ``SSL_CERT_DIR``, or ``http_transport="httpx2"`` (`#72 <https://github.com/litestar-org/litestar-email/pull/72>`_).
- Remove the optional ``litestar_email.extensions.dishka`` subpackage (``EmailProvider``), the ``[dishka]`` extra, and Dishka typing/loader helpers (``ensure_dishka``, ``DISHKA_INSTALLED``, ``DishkaProvider``, ``DishkaScope``) (`#66 <https://github.com/litestar-org/litestar-email/pull/66>`_). See :doc:`usage/extensions` for container-agnostic external DI wiring with :meth:`EmailConfig.provide_service() <litestar_email.config.EmailConfig.provide_service>`.
- :meth:`SMTPBackend.open() <litestar_email.backends.smtp.SMTPBackend.open>` and :meth:`SMTPBackend.send_messages() <litestar_email.backends.smtp.SMTPBackend.send_messages>` now raise :class:`~litestar_email.exceptions.EmailAuthenticationError` even when ``fail_silently=True``, matching HTTP API backends (`#66 <https://github.com/litestar-org/litestar-email/pull/66>`_).
- :class:`~litestar_email.backends.gmail.GmailBackend` now treats ``access_token=""`` as an explicit empty static token and raises :class:`~litestar_email.exceptions.EmailAuthenticationError` instead of falling through to Google ADC (`#66 <https://github.com/litestar-org/litestar-email/pull/66>`_).
- Switch :class:`~litestar_email.backends.file.FileBackend` and :class:`~litestar_email.backends.gmail.GmailBackend` from ``anyio.to_thread.run_sync`` to ``asyncio.to_thread``, dropping the runtime ``anyio`` dependency (`#66 <https://github.com/litestar-org/litestar-email/pull/66>`_).
- When two :class:`~litestar_email.plugin.EmailPlugin` instances share ``email_service_dependency_key`` or ``email_service_state_key``, the first plugin in the list now wins instead of the last. Set distinct keys on each ``EmailConfig`` (`#66 <https://github.com/litestar-org/litestar-email/pull/66>`_).
- :class:`~litestar_email.templates.TemplateRenderer` now raises ``ValueError`` for absolute template paths and for names or aliases containing ``..`` (`#73 <https://github.com/litestar-org/litestar-email/pull/73>`_).

Added
^^^^^

- Restore :class:`~litestar_email.transports.httpx.HttpxTransport`, :class:`~litestar_email.transports.httpx.HttpxResponse`, :func:`~litestar_email.utils.module_loader.ensure_httpx`, ``HTTPX_INSTALLED``, and the ``[httpx]`` extra (``httpx>=0.29``) as the default transport alongside opt-in ``httpx2`` and ``aiohttp`` support, sharing a private slotted base in ``litestar_email.transports._httpx`` (`#72 <https://github.com/litestar-org/litestar-email/pull/72>`_).
- Dual-version Litestar 2 and 3 DI registration in ``litestar_email._compat`` (feature-checked via ``getattr``/``hasattr``), using ``Provide`` on Litestar 2 and ``Provider`` on Litestar 3 with both a named dependency and a delegating ``TypeDependency[EmailService]`` binding (`#53 <https://github.com/litestar-org/litestar-email/issues/53>`_, `#64 <https://github.com/litestar-org/litestar-email/issues/64>`_, `#66 <https://github.com/litestar-org/litestar-email/pull/66>`_).
- :meth:`EmailConfig.build_dependencies() <litestar_email.config.EmailConfig.build_dependencies>` to construct dependency mappings for a resolved scope (`#66 <https://github.com/litestar-org/litestar-email/pull/66>`_).
- :meth:`TemplateRenderer.is_cached() <litestar_email.templates.TemplateRenderer.is_cached>` and :meth:`TemplateRenderer.preload() <litestar_email.templates.TemplateRenderer.preload>` for checking and warming cached templates before rendering (`#66 <https://github.com/litestar-org/litestar-email/pull/66>`_).
- Optional ``api_url`` base URL override on :class:`~litestar_email.config.ResendConfig`, :class:`~litestar_email.config.SendGridConfig`, and :class:`~litestar_email.config.MailgunConfig` for custom endpoints or local email mocks (`#69 <https://github.com/litestar-org/litestar-email/pull/69>`_).
- Container-backed Mailpit and MailDotNull integration tests using ``pytest-databases`` (replacing ``tools/mailpit.py``) and a dedicated ``test (integration)`` CI job (`#70 <https://github.com/litestar-org/litestar-email/pull/70>`_).
- CI coverage for Litestar ``main`` (with ``-W error::litestar.exceptions.LitestarDeprecationWarning``) and a bare-install wheel smoke test building a Litestar app without CLI or optional extra packages (`#66 <https://github.com/litestar-org/litestar-email/pull/66>`_).

Changed
^^^^^^^

- Raise the minimum ``litestar`` dependency from ``>=2.24.0`` to ``>=2.25.0`` and drop the redundant direct ``msgspec`` dependency (`#66 <https://github.com/litestar-org/litestar-email/pull/66>`_).
- Raise the minimum ``litestar-queues`` extra from ``>=0.16.0`` to ``>=0.21.0`` (enabling ``[queues]`` in the Litestar ``main`` CI job, declaring ``non_retryable=(EmailAuthenticationError,)`` on :func:`~litestar_email.extensions.queues.create_send_email_task`, and adding ``jitter`` to ``_FallbackQueueRetryBackoff``), raise ``litestar-security`` from ``>=0.10.0`` to ``>=0.13.0``, and add a test-only ``svcs`` integration test for external DI wiring (`#67 <https://github.com/litestar-org/litestar-email/pull/67>`_).
- Remove ``allow-direct-references`` from ``[tool.hatch.metadata]`` (`#66 <https://github.com/litestar-org/litestar-email/pull/66>`_), split ``[dependency-groups]`` ``tests`` into composable ``backends``, ``extensions``, ``integration``, and ``test`` groups, scope ``docs`` and ``dev`` to Python ``>=3.14`` (dropping ``docutils`` 0.22.4 and ``sphinx`` 9.0/9.1 from ``uv.lock``), and isolate CI installs with ``--no-dev`` and ``--no-sync`` (`#68 <https://github.com/litestar-org/litestar-email/pull/68>`_, `#70 <https://github.com/litestar-org/litestar-email/pull/70>`_).
- Build full request URLs in ``MailgunBackend._send_message`` so custom ``api_url`` values with path prefixes behave the same on every transport. Custom ``HTTPTransport`` classes now receive an absolute URL from Mailgun and no ``base_url`` (`#69 <https://github.com/litestar-org/litestar-email/pull/69>`_).
- Replace single-context-manager ``AsyncExitStack`` usage in ``EmailConfig._provide_service_dependency`` with ``async with`` (`#66 <https://github.com/litestar-org/litestar-email/pull/66>`_).
- Consolidate duplicate MIME byte serialization, ``text/html`` alternative lookup, and the ``OPTIONAL_DEPENDENCIES`` map across backends and ``litestar_email.utils.module_loader`` (`#66 <https://github.com/litestar-org/litestar-email/pull/66>`_).
- Replace ``pyright`` with ``zuban`` alongside ``mypy``, enable ``disallow_any_generics = true``, set coverage ``fail_under = 90``, trim Ruff global ignores (including dropping ``PGH003``), and ban ``from __future__ import annotations`` with Ruff ``TID251`` instead of ``tools/no_future_annotations.py`` (`#66 <https://github.com/litestar-org/litestar-email/pull/66>`_).
- Bump GitHub Actions pins (``astral-sh/setup-uv`` to ``v10.4.2`` in `#58 <https://github.com/litestar-org/litestar-email/pull/58>`_, ``actions/upload-pages-artifact`` to ``v5.0.1``, ``codecov/codecov-action`` to ``v7.2.0``, and ``amannn/action-semantic-pull-request`` to ``v6.1.5`` in `#66 <https://github.com/litestar-org/litestar-email/pull/66>`_) and group Dependabot updates weekly with a 7-day cooldown (`#66 <https://github.com/litestar-org/litestar-email/pull/66>`_).
- Remove the documentation tools from the ``dev`` dependency group so contributors can use Python 3.11 through 3.15, record the 7-day dependency cooldown in ``uv.lock``, and install from the lockfile in CI (`#73 <https://github.com/litestar-org/litestar-email/pull/73>`_).
- Simplify the README, add Litestar classifiers and provider keywords to the package metadata, declare the license with ``License-Expression``, and limit the source distribution to ``src`` and the standard project files (`#75 <https://github.com/litestar-org/litestar-email/pull/75>`_).

Fixed
^^^^^

- Raise :class:`~litestar_email.exceptions.EmailDeliveryError` for any HTTP API response outside ``2xx``. Redirects previously counted as sent messages, and :class:`~litestar_email.transports.aiohttp.AiohttpTransport` no longer follows them (`#73 <https://github.com/litestar-org/litestar-email/pull/73>`_).
- Reject control characters in attachment MIME types in :class:`~litestar_email.backends.mailgun.MailgunBackend` (`#73 <https://github.com/litestar-org/litestar-email/pull/73>`_).
- Correct the documented :class:`~litestar_email.templates.TemplateRenderer` strict mode default and exception type (`#73 <https://github.com/litestar-org/litestar-email/pull/73>`_).
- Import :class:`~litestar_email.service.EmailService` at runtime in ``litestar_email.config`` and unquote DI provider annotations so applications injecting ``EmailService`` start cleanly on Litestar 3.0 (`#64 <https://github.com/litestar-org/litestar-email/issues/64>`_, `#66 <https://github.com/litestar-org/litestar-email/pull/66>`_).
- Preserve caller-registered ``dependencies``, ``signature_namespace``, and ``state`` entries in :meth:`EmailPlugin.on_app_init() <litestar_email.plugin.EmailPlugin.on_app_init>` instead of overwriting them (`#53 <https://github.com/litestar-org/litestar-email/issues/53>`_, `#66 <https://github.com/litestar-org/litestar-email/pull/66>`_).
- Offload default-chain SigV4 signing in :class:`~litestar_email.backends.ses.SESBackend` and uncached template reads in :meth:`SecurityEmailDispatcher.dispatch() <litestar_email.extensions.security.dispatcher.SecurityEmailDispatcher.dispatch>` via ``asyncio.to_thread`` (`#66 <https://github.com/litestar-org/litestar-email/pull/66>`_).
- Log suppressed exceptions across console, file, SMTP, and HTTP API backends (without logging message bodies or credentials) (`#66 <https://github.com/litestar-org/litestar-email/pull/66>`_).
- Handle non-finite ``Retry-After`` values (``inf``, ``-inf``, ``nan``) in ``BaseEmailBackend._parse_retry_after`` (`#66 <https://github.com/litestar-org/litestar-email/pull/66>`_).
- Require ``google-auth[requests]>=2.22.0`` in the ``[google]`` extra so :class:`~litestar_email.backends.gmail.GmailBackend` ADC token refresh includes the ``requests`` transport without relying on transitive test or docs packages (`#66 <https://github.com/litestar-org/litestar-email/pull/66>`_).
- Narrow optional-import fallbacks in ``litestar_email._typing`` to ``ModuleNotFoundError`` matching the requested module or parent package, and catch ``ValueError`` in ``module_available()`` (`#66 <https://github.com/litestar-org/litestar-email/pull/66>`_).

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
