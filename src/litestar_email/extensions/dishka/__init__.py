"""Optional Dishka dependency injection extension for litestar-email.

Install with ``pip install litestar-email[dishka]``.
"""

from litestar_email.extensions.dishka.provider import EmailProvider

__all__ = ("EmailProvider",)
