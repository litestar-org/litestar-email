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

Email support for Litestar applications. This plugin provides a pluggable email backend
system for sending transactional emails with support for multiple providers.

## Installation

```bash
uv add litestar-email
# or
pip install litestar-email
```

Install optional extras for the transports, backends, and integrations you need:

```bash
# Default HTTP transport for API backends (Resend, SendGrid, Mailgun, SES, Gmail)
pip install "litestar-email[httpx]"

# Alternative HTTP transports
pip install "litestar-email[httpx2]"
pip install "litestar-email[aiohttp]"

# Async SMTP backend (STARTTLS, SSL, SASL XOAUTH2)
pip install "litestar-email[smtp]"

# Amazon SES API v2 backend (adds botocore for SigV4 signing)
pip install "litestar-email[ses,httpx]"

# Gmail REST API v1 with Google ADC / Workspace delegation
pip install "litestar-email[google,httpx]"

# Optional integrations
pip install "litestar-email[queues]"
pip install "litestar-email[security]"
```

Requires Python `3.11`–`3.15` and Litestar `>=2.25.0`.

## Usage

```python
from litestar import Litestar
from litestar_email import EmailConfig, EmailPlugin

config = EmailConfig(
    backend="console",
    from_email="noreply@example.com",
    from_name="My App",
)

app = Litestar(plugins=[EmailPlugin(config=config)])
```

For production, pass a backend config object directly:

```python
from litestar_email import EmailConfig, EmailPlugin, SMTPConfig

config = EmailConfig(
    backend=SMTPConfig(host="smtp.example.com", port=587, use_tls=True),
    from_email="noreply@example.com",
)

app = Litestar(plugins=[EmailPlugin(config=config)])
```

### Sending Email

```python
from litestar_email import EmailMessage

message = EmailMessage(
    subject="Welcome",
    body="Thanks for signing up.",
    to=["user@example.com"],
)

async with config.provide_service() as mailer:
    await mailer.send_message(message)
```

If `message.from_email` is omitted, the service uses `config.from_email` and `config.from_name` as defaults. Set `enabled=False` on `EmailConfig` to turn sends into no-ops without opening backend connections.

### Dependency Injection

The plugin registers a handler-scoped `mailer` dependency on both Litestar `2.25+` and Litestar `3.0` (`NamedDependency[EmailService]`), and adds a matching typed binding on Litestar `3.0+` (`TypeDependency[EmailService]`):

```python
from litestar import get
from litestar.di import NamedDependency
from litestar.params import FromPath
from litestar_email import EmailMessage, EmailService

@get("/welcome/{email:str}")
async def send_welcome(email: FromPath[str], mailer: NamedDependency[EmailService]) -> dict[str, str]:
    await mailer.send_message(
        EmailMessage(subject="Welcome", body="Thanks for signing up.", to=[email]),
    )
    return {"status": "sent"}
```

On Litestar `3.0+`, you can also inject `mailer: TypeDependency[EmailService]`; both markers share one `EmailService` instance and honor overrides on the configured dependency key. When registering multiple `EmailPlugin` instances, give each `EmailConfig` unique `email_service_dependency_key` and `email_service_state_key` values.

Inside a request or `async with config.provide_service()`, the backend connection opens lazily on the first non-empty send, is reused for subsequent sends in that scope, and closes on exit.

### HTML Email & Templates

```python
from litestar_email import EmailMultiAlternatives

message = EmailMultiAlternatives(
    subject="Welcome",
    body="Thanks for signing up.",
    html_body="<h1>Welcome</h1><p>Thanks for signing up.</p>",
    to=["user@example.com"],
)
```

For file-backed templates with automatic HTML escaping, URL scheme validation, aliases, and plain-text conversion, use `TemplateRenderer`:

```python
from pathlib import Path
from litestar_email import TemplateRenderer

renderer = TemplateRenderer(Path("templates"), url_keys={"VERIFY_URL"})
message = renderer.render_message(
    "welcome",
    subject="Welcome",
    to=["user@example.com"],
    context={"USER_NAME": "Ada", "VERIFY_URL": "https://app.example.com/verify"},
)
```

### Message Serialization & Optional Extensions

`EmailMessage.to_dict()` and `EmailMessage.from_dict()` produce JSON-safe payloads (with base64-encoded binary attachments) suitable for workers and outbox tables. Optional subpackages live under `litestar_email.extensions`:

- `litestar_email.extensions.queues` (`[queues]`): `create_send_email_task()` and `enqueue_email()` with exponential retry backoff and `EmailAuthenticationError` mapped to `NonRetryableError`.
- `litestar_email.extensions.security` (`[security]`): `SecurityEmailDispatcher` adapting `NotificationCommand` to `TemplateRenderer` + `EmailService` or an async `enqueue` hook.

To wire `EmailConfig.provide_service()` into an external DI container, see the extensions guide.

## Available Backends

| Backend | Config Class | Extra | Use Case |
|---|---|---|---|
| `console` | - | - | Development (prints to stdout/stream) |
| `memory` | - | - | Testing (stores in class-level outbox) |
| `file` | `FileConfig` | - | Development (unique `.eml` / `.txt` files) |
| `smtp` | `SMTPConfig` | `smtp` | SMTP servers, Workspace relay, SASL `XOAUTH2` |
| `gmail` | `GmailConfig` | HTTP extra, optional `google` | Gmail REST API v1 (send or create drafts) |
| `resend` | `ResendConfig` | `httpx` / `httpx2` / `aiohttp` | Resend HTTP API |
| `sendgrid` | `SendGridConfig` | `httpx` / `httpx2` / `aiohttp` | SendGrid v3 HTTP API |
| `mailgun` | `MailgunConfig` | `httpx` / `httpx2` / `aiohttp` | Mailgun HTTP API (US / EU) |
| `ses` | `SESConfig` | `ses` + HTTP extra | Amazon SES API v2 (`Simple` and `Raw` MIME) |

API backends accept `http_transport="httpx"` (default), `http_transport="httpx2"`, `http_transport="aiohttp"`, or a custom `HTTPTransport` subclass (such as `HttpxTransport(transport=httpx.MockTransport(...))` in tests).

## Testing

```python
from litestar_email.backends import InMemoryBackend

def test_sends_welcome_email() -> None:
    InMemoryBackend.clear()
    ...
    assert len(InMemoryBackend.outbox) == 1
    assert InMemoryBackend.outbox[0].subject == "Welcome"
```

## Development

```bash
make install    # Install dependencies
make test       # Run tests
make lint       # Run prek, mypy, zuban, slotscheck, and zizmor
make docs       # Build Sphinx documentation (Python 3.14+)
make check-all  # Run lint, unit tests, and integration tests (needs Docker or Podman)
```

Development works on any supported Python version. Only the documentation build needs Python `3.14` or later.

## License

MIT
