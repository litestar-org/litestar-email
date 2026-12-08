"""Module loading utilities for litestar-email.

Provides functions for ensuring optional dependencies are installed before they
are used, raising :class:`~litestar_email.exceptions.MissingDependencyError`
with installation guidance when absent.
"""

from litestar_email.exceptions import MissingDependencyError
from litestar_email.utils.dependencies import module_available

__all__ = (
    "ensure_aiohttp",
    "ensure_aiosmtplib",
    "ensure_botocore",
    "ensure_dishka",
    "ensure_google_auth",
    "ensure_httpx2",
    "ensure_litestar_queues",
    "ensure_litestar_security",
)


def ensure_httpx2() -> None:
    """Ensure ``httpx2`` is available for HTTP transports."""
    _require_dependency("httpx2")


def ensure_aiohttp() -> None:
    """Ensure ``aiohttp`` is available for HTTP transports."""
    _require_dependency("aiohttp")


def ensure_aiosmtplib() -> None:
    """Ensure ``aiosmtplib`` is available for the SMTP backend."""
    _require_dependency("aiosmtplib", install_package="smtp")


def ensure_botocore() -> None:
    """Ensure ``botocore`` is available for the Amazon SES backend."""
    _require_dependency("botocore", install_package="ses")


def ensure_google_auth() -> None:
    """Ensure ``google-auth`` is available for Google Application Default Credentials."""
    _require_dependency("google.auth", package_name="google-auth", install_package="google")


def ensure_dishka() -> None:
    """Ensure ``dishka`` is available for the Dishka DI extension."""
    _require_dependency("dishka")


def ensure_litestar_queues() -> None:
    """Ensure ``litestar-queues`` is available for the queues extension."""
    _require_dependency("litestar_queues", package_name="litestar-queues", install_package="queues")


def ensure_litestar_security() -> None:
    """Ensure ``litestar-security`` is available for the security extension."""
    _require_dependency("litestar_security", package_name="litestar-security", install_package="security")


def _require_dependency(
    module_name: str, *, package_name: str | None = None, install_package: str | None = None
) -> None:
    """Raise ``MissingDependencyError`` when an optional dependency is absent.

    Args:
        module_name: Dotted module name to check.
        package_name: Distribution name shown in the error message.
        install_package: Extra name suggested in ``pip install litestar-email[<extra>]``.

    Raises:
        MissingDependencyError: If ``module_name`` cannot be located.
    """
    if module_available(module_name):
        return

    package = package_name or module_name
    install = install_package or package
    raise MissingDependencyError(package=package, install_package=install)
