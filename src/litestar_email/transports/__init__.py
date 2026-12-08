"""HTTP transport layer for API-based email backends.

Provides pluggable async HTTP transport implementations for backends that
communicate over HTTP APIs (Resend, SendGrid, Mailgun, SES, Gmail). The default
transport uses ``httpx2``; applications already depending on ``aiohttp`` can opt
into ``http_transport="aiohttp"`` or supply a custom :class:`HTTPTransport`.
"""

from typing import TYPE_CHECKING

from litestar_email.transports.base import HTTPResponse, HTTPTransport
from litestar_email.transports.factory import get_transport

if TYPE_CHECKING:
    from litestar_email.transports.aiohttp import AiohttpResponse, AiohttpTransport
    from litestar_email.transports.httpx2 import Httpx2Response, Httpx2Transport

__all__ = (
    "AiohttpResponse",
    "AiohttpTransport",
    "HTTPResponse",
    "HTTPTransport",
    "Httpx2Response",
    "Httpx2Transport",
    "get_transport",
)


def __getattr__(name: str) -> object:
    """Lazily import concrete transport and response classes.

    Args:
        name: Attribute name to resolve.

    Returns:
        The requested transport or response class.

    Raises:
        AttributeError: If ``name`` is not exported by this package.
    """
    if name == "Httpx2Transport":
        from litestar_email.transports.httpx2 import Httpx2Transport

        return Httpx2Transport

    if name == "Httpx2Response":
        from litestar_email.transports.httpx2 import Httpx2Response

        return Httpx2Response

    if name == "AiohttpTransport":
        from litestar_email.transports.aiohttp import AiohttpTransport

        return AiohttpTransport

    if name == "AiohttpResponse":
        from litestar_email.transports.aiohttp import AiohttpResponse

        return AiohttpResponse

    msg = f"module {__name__!r} has no attribute {name!r}"
    raise AttributeError(msg)
