:layout: landing
:description: Email support for Litestar applications with pluggable async backends, templates, and optional extensions.

.. container::
    :name: home-head

    .. raw:: html

        <div class="le-hero">
            <img src="_static/banner-inline-light.svg" alt="Litestar Email" class="le-hero-banner le-hero-banner--light" width="840" height="220" />
            <img src="_static/banner-inline-dark.svg" alt="Litestar Email" class="le-hero-banner le-hero-banner--dark" width="840" height="220" />
        </div>

    .. container:: badges
        :name: badges

        .. image:: https://img.shields.io/github/actions/workflow/status/litestar-org/litestar-email/ci.yml?labelColor=202235&logo=github&logoColor=edb641&label=CI
            :alt: CI Workflow Status

        .. image:: https://img.shields.io/github/actions/workflow/status/litestar-org/litestar-email/docs.yml?labelColor=202235&logo=github&logoColor=edb641&label=Docs
            :alt: Docs Build Status

        .. image:: https://img.shields.io/pypi/v/litestar-email?labelColor=202235&color=edb641&logo=python&logoColor=edb641
            :alt: PyPI Version

        .. image:: https://img.shields.io/pypi/pyversions/litestar-email?labelColor=202235&color=edb641&logo=python&logoColor=edb641
            :alt: Supported Python Versions

        .. image:: https://img.shields.io/pypi/l/litestar-email?labelColor=202235&color=edb641
            :alt: License

.. rst-class:: lead

    Email support for Litestar applications. This plugin provides a pluggable email backend system for sending transactional emails with support for multiple providers.

Use a single async :class:`~litestar_email.service.EmailService` API across local console, in-memory, and file backends as well as SMTP (including SASL ``XOAUTH2``), Gmail REST API, Resend, SendGrid, Mailgun, and Amazon SES v2.

.. container:: buttons wrap

    .. raw:: html

        <a href="usage/quickstart.html" class="le-btn le-btn--primary btn-no-wrap">Get Started</a>
        <a href="usage/backends.html" class="le-btn le-btn--secondary btn-no-wrap">Backends</a>
        <a href="usage/extensions.html" class="le-btn le-btn--secondary btn-no-wrap">Extensions</a>
        <a href="reference/index.html" class="le-btn le-btn--secondary btn-no-wrap">API Reference</a>

.. grid:: 1 1 2 2
    :padding: 0
    :gutter: 3

    .. grid-item-card:: :octicon:`mail` Pluggable Async Backends
      :link: usage/backends
      :link-type: doc

      Deliver through SMTP, Gmail API, Resend, SendGrid, Mailgun, and Amazon SES v2, or inspect messages with console, in-memory, and ``.eml``/``.txt`` file backends.

    .. grid-item-card:: :octicon:`file-code` HTML Templates & Fallbacks
      :link: usage/templates
      :link-type: doc

      Render cached HTML templates with automatic escaping, URL scheme checks, template aliases, and plain-text conversion.

    .. grid-item-card:: :octicon:`plug` Optional Integrations
      :link: usage/extensions
      :link-type: doc

      Connect external DI containers, ``litestar-queues`` tasks with retry backoff, and ``litestar-security`` notification dispatch without bloating base installs.

    .. grid-item-card:: :octicon:`beaker` First-Class Testing
      :link: usage/testing
      :link-type: doc

      Test handlers using ``InMemoryBackend``, ``FileBackend``, Mailpit containers, or native ``httpx2.MockTransport`` injection.

.. toctree::
    :titlesonly:
    :caption: Documentation
    :hidden:

    Usage Guide <usage/index>
    API Reference <reference/index>

.. toctree::
    :titlesonly:
    :caption: Project
    :hidden:

    Changelog <changelog>
    Issues <https://github.com/litestar-org/litestar-email/issues>
    Code of Conduct <https://github.com/litestar-org/.github?tab=coc-ov-file>
