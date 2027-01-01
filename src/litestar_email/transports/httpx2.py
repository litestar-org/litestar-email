"""HTTP transport implementation using httpx2.

Alternative HTTP transport for applications that already depend on ``httpx2``.
Install with ``pip install litestar-email[httpx2]``.
"""

from typing import TYPE_CHECKING, Any, ClassVar

from litestar_email.transports._httpx import _BaseHttpxResponse, _BaseHttpxTransport
from litestar_email.utils.module_loader import ensure_httpx2

if TYPE_CHECKING:
    import httpx2

__all__ = ("Httpx2Response", "Httpx2Transport")


class Httpx2Response(_BaseHttpxResponse):
    """Response wrapper for ``httpx2.Response`` conforming to :class:`~litestar_email.transports.base.HTTPResponse`."""

    __slots__ = ()

    def __init__(self, response: "httpx2.Response") -> None:
        """Initialize with an ``httpx2.Response``.

        Args:
            response: The ``httpx2.Response`` instance to wrap.
        """
        super().__init__(response)


class Httpx2Transport(_BaseHttpxTransport[Httpx2Response]):
    """Alternative async HTTP transport backed by ``httpx2.AsyncClient``."""

    __slots__ = ()

    _module_name: ClassVar[str] = "httpx2"

    def __init__(self, transport: "httpx2.AsyncBaseTransport | None" = None) -> None:
        """Initialize the ``httpx2`` transport.

        Args:
            transport: Optional underlying ``httpx2.AsyncBaseTransport``.
        """
        ensure_httpx2()
        super().__init__(transport=transport)

    def _wrap_response(self, response: Any) -> Httpx2Response:
        """Wrap an ``httpx2.Response`` in :class:`Httpx2Response`."""
        return Httpx2Response(response)
