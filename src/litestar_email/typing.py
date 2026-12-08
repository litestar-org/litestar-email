"""Public typing helpers and optional-dependency availability facade.

This module is the supported import surface for optional dependency flags,
guards, and lazy type shims. Implementation details live in
:mod:`litestar_email._typing` so fallback shims can evolve without widening the
public API surface.
"""

from typing import TYPE_CHECKING, Any

from litestar_email import _typing
from litestar_email._typing import (
    AIOHTTP_INSTALLED,
    AIOSMTPLIB_INSTALLED,
    BOTOCORE_INSTALLED,
    DISHKA_INSTALLED,
    GOOGLE_AUTH_INSTALLED,
    HTTPX2_INSTALLED,
    LITESTAR_QUEUES_INSTALLED,
    LITESTAR_SECURITY_INSTALLED,
    MissingDependencyError,
    OptionalDependencyFlag,
    dependency_flag,
    ensure_aiohttp,
    ensure_aiosmtplib,
    ensure_botocore,
    ensure_dishka,
    ensure_google_auth,
    ensure_httpx2,
    ensure_litestar_queues,
    ensure_litestar_security,
    import_optional,
    module_available,
    require_dependency,
    reset_dependency_cache,
)

if TYPE_CHECKING:
    from litestar_email._typing import (
        DishkaProvider,
        DishkaScope,
        NotificationCommand,
        QueueNonRetryableError,
        QueueRetryBackoff,
        get_current_task_context,
        queue_task,
    )

__all__ = (
    "AIOHTTP_INSTALLED",
    "AIOSMTPLIB_INSTALLED",
    "BOTOCORE_INSTALLED",
    "DISHKA_INSTALLED",
    "GOOGLE_AUTH_INSTALLED",
    "HTTPX2_INSTALLED",
    "LITESTAR_QUEUES_INSTALLED",
    "LITESTAR_SECURITY_INSTALLED",
    "DishkaProvider",
    "DishkaScope",
    "MissingDependencyError",
    "NotificationCommand",
    "OptionalDependencyFlag",
    "QueueNonRetryableError",
    "QueueRetryBackoff",
    "dependency_flag",
    "ensure_aiohttp",
    "ensure_aiosmtplib",
    "ensure_botocore",
    "ensure_dishka",
    "ensure_google_auth",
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


def __getattr__(name: str) -> Any:
    """Delegate lazy optional-dependency attributes to :mod:`litestar_email._typing`."""
    if name in __all__:
        return getattr(_typing, name)
    msg = f"module {__name__!r} has no attribute {name!r}"
    raise AttributeError(msg)
