"""HTTP transport layer for API-based email backends.

Provides pluggable async HTTP transport implementations for backends that
communicate over HTTP APIs (Resend, SendGrid, Mailgun, SES, Gmail). The default
transport uses ``httpx``; applications already depending on ``httpx2`` or
``aiohttp`` can opt into ``http_transport="httpx2"``,
``http_transport="aiohttp"``, or supply a custom :class:`HTTPTransport`.
"""

from importlib import import_module
from typing import TYPE_CHECKING

from litestar_email.transports.base import HTTPResponse, HTTPTransport
from litestar_email.transports.factory import get_transport

if TYPE_CHECKING:
    from litestar_email.transports.aiohttp import AiohttpResponse, AiohttpTransport
    from litestar_email.transports.httpx import HttpxResponse, HttpxTransport
    from litestar_email.transports.httpx2 import Httpx2Response, Httpx2Transport

__all__ = (
    "AiohttpResponse",
    "AiohttpTransport",
    "HTTPResponse",
    "HTTPTransport",
    "Httpx2Response",
    "Httpx2Transport",
    "HttpxResponse",
    "HttpxTransport",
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
    exports = {
        "AiohttpResponse": "aiohttp",
        "AiohttpTransport": "aiohttp",
        "Httpx2Response": "httpx2",
        "Httpx2Transport": "httpx2",
        "HttpxResponse": "httpx",
        "HttpxTransport": "httpx",
    }
    submodule = exports.get(name)
    if submodule is not None:
        return getattr(import_module(f"litestar_email.transports.{submodule}"), name)

    msg = f"module {__name__!r} has no attribute {name!r}"
    raise AttributeError(msg)
