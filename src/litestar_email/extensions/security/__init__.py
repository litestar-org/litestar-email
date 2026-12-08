"""Optional ``litestar-security`` notification delivery extension.

Install with ``pip install litestar-email[security]``.
"""

from litestar_email.extensions.security.dispatcher import SecurityEmailDispatcher

__all__ = ("SecurityEmailDispatcher",)
