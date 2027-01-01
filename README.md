<div align="center">
  <picture>
    <source media="(prefers-color-scheme: dark)" srcset="https://raw.githubusercontent.com/litestar-org/branding/main/assets/projects/litestar-email/svg/banner-inline-dark.svg" />
    <source media="(prefers-color-scheme: light)" srcset="https://raw.githubusercontent.com/litestar-org/branding/main/assets/projects/litestar-email/svg/banner-inline-light.svg" />
    <img alt="Litestar Email" src="https://raw.githubusercontent.com/litestar-org/branding/main/assets/projects/litestar-email/svg/banner-inline-light.svg" width="640" />
  </picture>

  <p>
    <a href="https://github.com/litestar-org/litestar-email/actions/workflows/ci.yml"><img src="https://img.shields.io/github/actions/workflow/status/litestar-org/litestar-email/ci.yml?labelColor=202235&logo=github&logoColor=edb641&label=CI" alt="CI Status" /></a>
    <a href="https://github.com/litestar-org/litestar-email/actions/workflows/docs.yml"><img src="https://img.shields.io/github/actions/workflow/status/litestar-org/litestar-email/docs.yml?labelColor=202235&logo=github&logoColor=edb641&label=Docs" alt="Docs Status" /></a>
    <a href="https://pypi.org/project/litestar-email/"><img src="https://img.shields.io/pypi/v/litestar-email?labelColor=202235&color=edb641&logo=python&logoColor=edb641" alt="PyPI Version" /></a>
    <a href="https://pypi.org/project/litestar-email/"><img src="https://img.shields.io/pypi/pyversions/litestar-email?labelColor=202235&color=edb641&logo=python&logoColor=edb641" alt="Supported Python Versions" /></a>
    <a href="https://github.com/litestar-org/litestar-email/blob/main/LICENSE"><img src="https://img.shields.io/pypi/l/litestar-email?labelColor=202235&color=edb641" alt="License" /></a>
  </p>
</div>

Send email from your [Litestar](https://litestar.dev) app through SMTP, Gmail, Resend, SendGrid, Mailgun, or Amazon SES. Your code stays the same when you change providers.

[Documentation](https://litestar-org.github.io/litestar-email/) ·
[Quickstart](https://litestar-org.github.io/litestar-email/usage/quickstart.html) ·
[Changelog](https://litestar-org.github.io/litestar-email/changelog.html)

## Quickstart

```bash
pip install litestar-email
```

This app prints each email to your terminal, so you can try it without an account:

```python
from litestar import Litestar, post
from litestar.di import NamedDependency
from litestar_email import EmailConfig, EmailMessage, EmailPlugin, EmailService


@post("/welcome")
async def send_welcome(mailer: NamedDependency[EmailService]) -> dict[str, str]:
    await mailer.send_message(
        EmailMessage(subject="Welcome", body="Thanks for signing up.", to=["user@example.com"])
    )
    return {"status": "sent"}


email = EmailPlugin(config=EmailConfig(backend="console", from_email="noreply@example.com"))
app = Litestar(route_handlers=[send_welcome], plugins=[email])
```

## Send real email

Install the extra for your provider, then change the backend. Your handlers stay the same.

```bash
pip install "litestar-email[httpx]"
```

```python
import os

from litestar_email import EmailConfig, EmailPlugin, ResendConfig

email = EmailPlugin(
    config=EmailConfig(
        backend=ResendConfig(api_key=os.environ["RESEND_API_KEY"]),
        from_email="noreply@example.com",
    )
)
```

| Send with | Backend | Extra |
|---|---|---|
| SMTP | `SMTPConfig` | `smtp` |
| Gmail API | `GmailConfig` | `httpx` (add `google` for default credentials) |
| Resend | `ResendConfig` | `httpx` |
| SendGrid | `SendGridConfig` | `httpx` |
| Mailgun | `MailgunConfig` | `httpx` |
| Amazon SES | `SESConfig` | `httpx,ses` |
| Terminal output | `"console"` | none |
| Local files | `FileConfig` | none |
| Memory, for tests | `"memory"` | none |

See the [backends guide](https://litestar-org.github.io/litestar-email/usage/backends.html) for provider settings and other HTTP clients.

## HTML templates

`TemplateRenderer` fills in an HTML file, escapes the values, and creates the plain-text version:

```python
from litestar_email import TemplateRenderer

templates = TemplateRenderer("templates")
message = templates.render_message(
    "welcome",
    to="user@example.com",
    subject="Welcome",
    context={"NAME": "Ada"},
)
```

## Testing

Use the `"memory"` backend and check what was sent:

```python
from litestar_email.backends import InMemoryBackend

InMemoryBackend.clear()
# call your handler
assert InMemoryBackend.outbox[0].subject == "Welcome"
```

## Learn more

- [Send from a background queue](https://litestar-org.github.io/litestar-email/usage/extensions.html) with `litestar-queues`
- [Send account emails](https://litestar-org.github.io/litestar-email/usage/extensions.html) with `litestar-security`
- [Use another dependency injection container](https://litestar-org.github.io/litestar-email/usage/extensions.html)
- [Test against a local mail server](https://litestar-org.github.io/litestar-email/usage/testing.html)

Requires Python 3.11+ and Litestar 2.25+. Litestar 3 support is tested against its development branch.

## Contributing

```bash
make install
make test
make lint
```

`make docs` needs Python 3.14+. `make check-all` also runs the integration tests, which need Docker or Podman.

## License

[MIT](https://github.com/litestar-org/litestar-email/blob/main/LICENSE)
