HTML Templates
==============

:class:`~litestar_email.templates.TemplateRenderer` provides zero-dependency HTML template rendering with automatic HTML escaping, placeholder URL validation, template name aliasing, caching, and plain-text fallback generation via :func:`~litestar_email.templates.html_to_text`.

Basic Usage
-----------

Store ``.html`` files with ``{{KEY}}`` placeholders in a directory:

.. code-block:: html

    <!-- templates/email-verification.html -->
    <h1>Verify your email</h1>
    <p>Hi {{USER_NAME}},</p>
    <p><a href="{{VERIFICATION_URL}}">Confirm your address</a></p>

Render into an :class:`~litestar_email.message.EmailMultiAlternatives` message:

.. code-block:: python

    from pathlib import Path
    from litestar_email import TemplateRenderer

    renderer = TemplateRenderer(
        Path("templates"),
        aliases={"local.verify": "email-verification"},
        url_keys={"VERIFICATION_URL"},
        defaults={"APP_NAME": "My App"},
    )

    message = renderer.render_message(
        "local.verify",
        subject="Verify your email address",
        to=["user@example.com"],
        context={
            "USER_NAME": "Ada Lovelace",
            "VERIFICATION_URL": "https://app.example.com/verify?token=abc",
        },
    )

Security & Escaping Defaults
----------------------------

- **HTML escaping**: Every substituted placeholder value is escaped with ``html.escape(..., quote=True)``.
- **URL validation**: Keys listed in ``url_keys`` must resolve to absolute ``http://`` or ``https://`` URLs with a non-empty host. Schemes such as ``javascript:`` or ``data:`` raise ``ValueError``.
- **Path containment**: Template names and aliases must be relative paths inside the configured directory. Absolute paths and names containing ``..`` raise ``ValueError``.
- **Strict mode**: By default, a placeholder with no value renders as ``{{MISSING:KEY}}``. Pass ``strict=True`` to raise ``KeyError`` instead.
- **Plain-text fallback**: :meth:`~litestar_email.templates.TemplateRenderer.render_message` uses :func:`~litestar_email.templates.html_to_text` to derive a readable plain-text body automatically when ``text_body`` is not supplied.

Plain-Text Conversion
---------------------

Use :func:`~litestar_email.templates.html_to_text` directly when converting arbitrary HTML bodies:

.. code-block:: python

    from litestar_email import html_to_text

    text = html_to_text("<h1>Hello</h1><p>Visit <a href='https://litestar.dev'>Litestar</a>.</p>")
