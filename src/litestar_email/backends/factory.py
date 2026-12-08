"""Backend registry and factory functions.

Public API: ``get_backend``, ``get_backend_class``, ``list_backends``,
``email_backend``. Re-exported from :mod:`litestar_email.backends`.
"""

from collections.abc import Callable
from functools import lru_cache
from importlib import import_module
from inspect import signature
from typing import TYPE_CHECKING, Any, TypeVar

from litestar_email.backends.base import BaseEmailBackend

if TYPE_CHECKING:
    from litestar_email.config import BackendConfig, EmailConfig

__all__ = ("email_backend", "get_backend", "get_backend_class", "list_backends")

BackendT = TypeVar("BackendT", bound=BaseEmailBackend)
_backend_registry: dict[str, type[BaseEmailBackend]] = {}


def email_backend(name: str) -> Callable[[type[BackendT]], type[BackendT]]:
    """Decorator registering a backend subclass under a short name.

    Args:
        name: Short registry name (for example, ``"console"`` or ``"custom"``).

    Returns:
        Class decorator that registers and returns the backend class unchanged.
    """

    def decorator(cls: type[BackendT]) -> type[BackendT]:
        _backend_registry[name] = cls
        return cls

    return decorator


def get_backend_class(backend_path: str) -> type[BaseEmailBackend]:
    """Return a backend class by registered short name or dotted import path.

    Args:
        backend_path: Short name (for example, ``"console"``) or dotted path
            (for example, ``"myapp.backends.CustomBackend"``).

    Returns:
        Resolved backend subclass.

    Raises:
        ValueError: If an unknown short name is given.
    """
    _register_builtins()

    if backend_path in _backend_registry:
        return _backend_registry[backend_path]

    if "." not in backend_path:
        msg = f"Unknown backend: {backend_path!r}. Available: {list(_backend_registry.keys())}"
        raise ValueError(msg)

    module_path, class_name = backend_path.rsplit(".", 1)
    module = import_module(module_path)
    resolved: type[BaseEmailBackend] = getattr(module, class_name)
    return resolved


def get_backend(
    backend: "str | BackendConfig" = "console", fail_silently: bool | None = None, config: "EmailConfig | None" = None
) -> BaseEmailBackend:
    """Instantiate a backend by short name, dotted import path, or config object.

    Args:
        backend: Short name, import path, or :data:`BackendConfig` instance.
        fail_silently: Optional override for ``fail_silently``.
        config: Optional :class:`EmailConfig` supplying default sender and error settings.

    Returns:
        Instantiated :class:`BaseEmailBackend`.
    """
    backend_config: Any = None
    if isinstance(backend, str):
        backend_class = get_backend_class(backend)
    else:
        backend_name = _get_backend_name_for_config(backend)
        backend_class = get_backend_class(backend_name)
        backend_config = backend

    default_from_email: str | None = None
    default_from_name: str | None = None
    resolved_fail_silently = fail_silently if fail_silently is not None else False
    if config is not None:
        default_from_email = config.from_email
        default_from_name = config.from_name
        if fail_silently is None:
            resolved_fail_silently = config.fail_silently

    backend_kwargs: dict[str, Any] = {
        "fail_silently": resolved_fail_silently,
        "default_from_email": default_from_email,
        "default_from_name": default_from_name,
    }
    if backend_config is not None:
        backend_kwargs["config"] = backend_config

    init_signature = signature(backend_class.__init__)
    accepts_kwargs = any(param.kind == param.VAR_KEYWORD for param in init_signature.parameters.values())
    if not accepts_kwargs:
        backend_kwargs = {key: value for key, value in backend_kwargs.items() if key in init_signature.parameters}

    return backend_class(**backend_kwargs)


def list_backends() -> list[str]:
    """Return all registered backend short names."""
    _register_builtins()
    return list(_backend_registry.keys())


@lru_cache(maxsize=1)
def _register_builtins() -> None:
    """Lazily register built-in backends to avoid circular imports at package load."""
    from litestar_email.backends.console import ConsoleBackend
    from litestar_email.backends.file import FileBackend
    from litestar_email.backends.gmail import GmailBackend
    from litestar_email.backends.mailgun import MailgunBackend
    from litestar_email.backends.memory import InMemoryBackend
    from litestar_email.backends.resend import ResendBackend
    from litestar_email.backends.sendgrid import SendGridBackend
    from litestar_email.backends.ses import SESBackend
    from litestar_email.backends.smtp import SMTPBackend

    _backend_registry.setdefault("console", ConsoleBackend)
    _backend_registry.setdefault("memory", InMemoryBackend)
    _backend_registry.setdefault("file", FileBackend)
    _backend_registry.setdefault("gmail", GmailBackend)
    _backend_registry.setdefault("smtp", SMTPBackend)
    _backend_registry.setdefault("resend", ResendBackend)
    _backend_registry.setdefault("ses", SESBackend)
    _backend_registry.setdefault("sendgrid", SendGridBackend)
    _backend_registry.setdefault("mailgun", MailgunBackend)


def _get_backend_name_for_config(backend_config: "BackendConfig") -> str:
    """Map a backend config dataclass instance to its registered short name."""
    from litestar_email.config import (
        FileConfig,
        GmailConfig,
        MailgunConfig,
        ResendConfig,
        SendGridConfig,
        SESConfig,
        SMTPConfig,
    )

    config_to_backend: dict[type, str] = {
        FileConfig: "file",
        GmailConfig: "gmail",
        SMTPConfig: "smtp",
        ResendConfig: "resend",
        SESConfig: "ses",
        SendGridConfig: "sendgrid",
        MailgunConfig: "mailgun",
    }

    for config_type, backend_name in config_to_backend.items():
        if isinstance(backend_config, config_type):
            return backend_name

    msg = f"Unknown backend config type: {type(backend_config).__name__}"
    raise ValueError(msg)
