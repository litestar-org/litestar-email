"""Transport factory.

Public API: :func:`get_transport`. Re-exported from
:mod:`litestar_email.transports`.
"""

from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from litestar_email.transports.base import HTTPTransport

__all__ = ("get_transport",)


def get_transport(transport: 'str | type["HTTPTransport"]' = "httpx") -> "HTTPTransport":
    """Return an HTTP transport instance by name or custom class.

    Args:
        transport: Either ``"httpx"``, ``"httpx2"``, ``"aiohttp"``, or a custom class
            conforming to :class:`~litestar_email.transports.base.HTTPTransport`.

    Returns:
        An instantiated HTTP transport.

    Raises:
        ValueError: If an unknown transport name is supplied.
    """
    if isinstance(transport, str):
        if transport == "httpx":
            from litestar_email.transports.httpx import HttpxTransport

            return HttpxTransport()

        if transport == "httpx2":
            from litestar_email.transports.httpx2 import Httpx2Transport

            return Httpx2Transport()

        if transport == "aiohttp":
            from litestar_email.transports.aiohttp import AiohttpTransport

            return AiohttpTransport()

        msg = f"Unknown transport: {transport!r}. Available transports: 'httpx', 'httpx2', 'aiohttp'"
        raise ValueError(msg)

    return transport()
