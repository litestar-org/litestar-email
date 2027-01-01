"""Private optional-dependency typing shims and lazy module loaders.

Public callers should import from :mod:`litestar_email.typing` rather than this
private module so fallback shims can evolve without widening the public API.
"""

from dataclasses import dataclass
from importlib import import_module
from types import ModuleType
from typing import TYPE_CHECKING, Any, NoReturn

from litestar_email.exceptions import MissingDependencyError
from litestar_email.utils.dependencies import (
    OptionalDependencyFlag,
    dependency_flag,
    module_available,
    reset_dependency_cache,
)
from litestar_email.utils.module_loader import (
    OPTIONAL_DEPENDENCIES,
    ensure_aiohttp,
    ensure_aiosmtplib,
    ensure_botocore,
    ensure_google_auth,
    ensure_httpx,
    ensure_httpx2,
    ensure_litestar_queues,
    ensure_litestar_security,
)

if TYPE_CHECKING:
    from litestar_queues import NonRetryableError as QueueNonRetryableError
    from litestar_queues import RetryBackoff as QueueRetryBackoff
    from litestar_queues import get_current_task_context
    from litestar_queues import task as queue_task
    from litestar_security.accounts import NotificationCommand

__all__ = (
    "AIOHTTP_INSTALLED",
    "AIOSMTPLIB_INSTALLED",
    "BOTOCORE_INSTALLED",
    "GOOGLE_AUTH_INSTALLED",
    "HTTPX2_INSTALLED",
    "HTTPX_INSTALLED",
    "LITESTAR_QUEUES_INSTALLED",
    "LITESTAR_SECURITY_INSTALLED",
    "MissingDependencyError",
    "NotificationCommand",
    "OptionalDependencyFlag",
    "QueueNonRetryableError",
    "QueueRetryBackoff",
    "dependency_flag",
    "ensure_aiohttp",
    "ensure_aiosmtplib",
    "ensure_botocore",
    "ensure_google_auth",
    "ensure_httpx",
    "ensure_httpx2",
    "ensure_litestar_queues",
    "ensure_litestar_security",
    "get_current_task_context",
    "import_optional",
    "module_available",
    "queue_task",
    "require_dependency",
    "reset_dependency_cache",
)

AIOHTTP_INSTALLED: OptionalDependencyFlag = dependency_flag("aiohttp")
AIOSMTPLIB_INSTALLED: OptionalDependencyFlag = dependency_flag("aiosmtplib")
BOTOCORE_INSTALLED: OptionalDependencyFlag = dependency_flag("botocore")
GOOGLE_AUTH_INSTALLED: OptionalDependencyFlag = dependency_flag("google.auth")
HTTPX_INSTALLED: OptionalDependencyFlag = dependency_flag("httpx")
HTTPX2_INSTALLED: OptionalDependencyFlag = dependency_flag("httpx2")
LITESTAR_QUEUES_INSTALLED: OptionalDependencyFlag = dependency_flag("litestar_queues")
LITESTAR_SECURITY_INSTALLED: OptionalDependencyFlag = dependency_flag("litestar_security")


def import_optional(module_name: str) -> ModuleType | None:
    """Import an optional module and return ``None`` if unavailable.

    Args:
        module_name: Dotted module path to import.

    Returns:
        The imported module, or ``None`` when not installed.
    """
    if not module_available(module_name):
        return None
    try:
        return import_module(module_name)
    except ModuleNotFoundError as exc:
        if _is_missing_target(exc, module_name):
            return None
        raise


def require_dependency(module_name: str) -> ModuleType:
    """Import an optional module or raise :class:`MissingDependencyError`.

    Args:
        module_name: Dotted module path to import.

    Returns:
        The imported module.

    Raises:
        MissingDependencyError: When the requested module cannot be loaded.
    """
    loaded = import_optional(module_name)
    if loaded is not None:
        return loaded
    package_name, extra_name = OPTIONAL_DEPENDENCIES.get(module_name, (module_name, module_name))
    raise MissingDependencyError(package=package_name, install_package=extra_name)


@dataclass(slots=True)
class _FallbackQueueRetryBackoff:
    """Fallback shim for ``litestar_queues.RetryBackoff``."""

    initial_delay: float = 2.0
    multiplier: float = 2.0
    max_delay: float = 120.0
    jitter: float = 0.0


class _FallbackQueueNonRetryableError(Exception):
    """Fallback shim for ``litestar_queues.NonRetryableError``."""


class _FallbackNotificationCommand:
    """Fallback shim for ``litestar_security.accounts.NotificationCommand``."""

    __slots__ = ()

    def __init__(self, *_args: Any, **_kwargs: Any) -> None:
        ensure_litestar_security()


def _fallback_queue_task(*_args: Any, **_kwargs: Any) -> NoReturn:
    """Fallback decorator shim when ``litestar-queues`` is not installed."""
    raise MissingDependencyError(package="litestar-queues", install_package="queues")


def _fallback_get_current_task_context() -> None:
    """Fallback task context helper returning ``None`` when absent."""
    return


_LAZY_ATTRS: dict[str, tuple[str, str, Any]] = {
    "NotificationCommand": ("litestar_security.accounts", "NotificationCommand", _FallbackNotificationCommand),
    "QueueNonRetryableError": ("litestar_queues", "NonRetryableError", _FallbackQueueNonRetryableError),
    "QueueRetryBackoff": ("litestar_queues", "RetryBackoff", _FallbackQueueRetryBackoff),
    "get_current_task_context": ("litestar_queues", "get_current_task_context", _fallback_get_current_task_context),
    "queue_task": ("litestar_queues", "task", _fallback_queue_task),
}


def __getattr__(name: str) -> Any:
    """Lazily resolve optional dependency symbols or return their fallback shim.

    Args:
        name: Requested attribute name.

    Returns:
        The live dependency symbol when installed, otherwise its fallback shim.

    Raises:
        AttributeError: When ``name`` is not a recognized lazy attribute.
    """
    spec = _LAZY_ATTRS.get(name)
    if spec is None:
        msg = f"module {__name__!r} has no attribute {name!r}"
        raise AttributeError(msg)
    module_name, attr_name, fallback = spec
    root_module = module_name.split(".", 1)[0]
    if not module_available(root_module):
        return fallback
    try:
        module = import_module(module_name)
    except ModuleNotFoundError as exc:
        if _is_missing_target(exc, module_name):
            return fallback
        raise
    return getattr(module, attr_name)


def _is_missing_target(exc: ModuleNotFoundError, module_name: str) -> bool:
    """Return whether ``exc`` reports ``module_name`` or a parent package as missing."""
    missing = exc.name
    if not missing:
        return False
    return missing == module_name or module_name.startswith(f"{missing}.")
