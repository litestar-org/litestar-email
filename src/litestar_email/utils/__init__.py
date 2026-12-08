"""Utilities for litestar-email.

Provides cached optional dependency checks and ``ensure_*`` guard helpers.
"""

from litestar_email.utils.dependencies import (
    OptionalDependencyFlag,
    dependency_flag,
    module_available,
    reset_dependency_cache,
)
from litestar_email.utils.module_loader import (
    ensure_aiohttp,
    ensure_aiosmtplib,
    ensure_botocore,
    ensure_dishka,
    ensure_google_auth,
    ensure_httpx2,
    ensure_litestar_queues,
    ensure_litestar_security,
)

__all__ = (
    "OptionalDependencyFlag",
    "dependency_flag",
    "ensure_aiohttp",
    "ensure_aiosmtplib",
    "ensure_botocore",
    "ensure_dishka",
    "ensure_google_auth",
    "ensure_httpx2",
    "ensure_litestar_queues",
    "ensure_litestar_security",
    "module_available",
    "reset_dependency_cache",
)
