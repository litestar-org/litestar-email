"""Module loading utilities for litestar-email.

Provides functions for ensuring optional dependencies are installed before they
are used, raising :class:`~litestar_email.exceptions.MissingDependencyError`
with installation guidance when absent.
"""

from litestar_email.exceptions import MissingDependencyError
from litestar_email.utils.dependencies import module_available

__all__ = (
    "OPTIONAL_DEPENDENCIES",
    "ensure_aiohttp",
    "ensure_aiosmtplib",
    "ensure_botocore",
    "ensure_google_auth",
    "ensure_httpx",
    "ensure_httpx2",
    "ensure_litestar_queues",
    "ensure_litestar_security",
)

OPTIONAL_DEPENDENCIES: dict[str, tuple[str, str]] = {
    "aiohttp": ("aiohttp", "aiohttp"),
    "aiosmtplib": ("aiosmtplib", "smtp"),
    "botocore": ("botocore", "ses"),
    "google.auth": ("google-auth", "google"),
    "httpx": ("httpx", "httpx"),
    "httpx2": ("httpx2", "httpx2"),
    "litestar_queues": ("litestar-queues", "queues"),
    "litestar_security": ("litestar-security", "security"),
}


def ensure_httpx() -> None:
    """Ensure ``httpx`` is available for HTTP transports."""
    _require_dependency("httpx")


def ensure_httpx2() -> None:
    """Ensure ``httpx2`` is available for HTTP transports."""
    _require_dependency("httpx2")


def ensure_aiohttp() -> None:
    """Ensure ``aiohttp`` is available for HTTP transports."""
    _require_dependency("aiohttp")


def ensure_aiosmtplib() -> None:
    """Ensure ``aiosmtplib`` is available for the SMTP backend."""
    _require_dependency("aiosmtplib")


def ensure_botocore() -> None:
    """Ensure ``botocore`` is available for the Amazon SES backend."""
    _require_dependency("botocore")


def ensure_google_auth() -> None:
    """Ensure ``google-auth`` is available for Google Application Default Credentials."""
    _require_dependency("google.auth")


def ensure_litestar_queues() -> None:
    """Ensure ``litestar-queues`` is available for the queues extension."""
    _require_dependency("litestar_queues")


def ensure_litestar_security() -> None:
    """Ensure ``litestar-security`` is available for the security extension."""
    _require_dependency("litestar_security")


def _require_dependency(module_name: str) -> None:
    """Raise ``MissingDependencyError`` when an optional dependency is absent.

    Args:
        module_name: Dotted module name to check.

    Raises:
        MissingDependencyError: If ``module_name`` cannot be located.
    """
    if module_available(module_name):
        return

    package, install = OPTIONAL_DEPENDENCIES.get(module_name, (module_name, module_name))
    raise MissingDependencyError(package=package, install_package=install)
