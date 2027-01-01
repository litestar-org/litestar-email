"""HTTP transport implementation using httpx.

This module provides the default HTTP transport for API-based email backends.
Install with ``pip install litestar-email[httpx]``.
"""

from typing import TYPE_CHECKING, Any, ClassVar

from litestar_email.transports._httpx import _BaseHttpxResponse, _BaseHttpxTransport
from litestar_email.utils.module_loader import ensure_httpx

if TYPE_CHECKING:
    import httpx

__all__ = ("HttpxResponse", "HttpxTransport")


class HttpxResponse(_BaseHttpxResponse):
    """Response wrapper for ``httpx.Response`` conforming to :class:`~litestar_email.transports.base.HTTPResponse`."""

    __slots__ = ()

    def __init__(self, response: "httpx.Response") -> None:
        """Initialize with an ``httpx.Response``.

        Args:
            response: The ``httpx.Response`` instance to wrap.
        """
        super().__init__(response)


class HttpxTransport(_BaseHttpxTransport[HttpxResponse]):
    """Default async HTTP transport backed by ``httpx.AsyncClient``."""

    __slots__ = ()

    _module_name: ClassVar[str] = "httpx"

    def __init__(self, transport: "httpx.AsyncBaseTransport | None" = None) -> None:
        """Initialize the ``httpx`` transport.

        Args:
            transport: Optional underlying ``httpx.AsyncBaseTransport``.
        """
        ensure_httpx()
        super().__init__(transport=transport)

    def _wrap_response(self, response: Any) -> HttpxResponse:
        """Wrap an ``httpx.Response`` in :class:`HttpxResponse`."""
        return HttpxResponse(response)
