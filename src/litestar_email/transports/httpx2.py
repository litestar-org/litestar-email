"""HTTP transport implementation using httpx2.

This module provides the default HTTP transport for API-based email backends.
"""

from typing import TYPE_CHECKING, Any, Self, cast

from litestar_email.exceptions import EmailConnectionError
from litestar_email.utils.module_loader import ensure_httpx2

if TYPE_CHECKING:
    from collections.abc import Mapping

    import httpx2

__all__ = ("Httpx2Response", "Httpx2Transport")


class Httpx2Response:
    """Response wrapper for ``httpx2.Response`` conforming to :class:`HTTPResponse`."""

    __slots__ = ("_response",)

    def __init__(self, response: "httpx2.Response") -> None:
        """Initialize with an ``httpx2.Response``.

        Args:
            response: The ``httpx2.Response`` instance to wrap.
        """
        self._response = response

    @property
    def status_code(self) -> int:
        """HTTP status code."""
        return self._response.status_code

    async def text(self) -> str:
        """Return the decoded response body as text.

        Async for protocol compatibility; ``httpx2`` responses are already read.
        """
        return self._response.text

    def get_header(self, name: str, default: str | None = None) -> str | None:
        """Return a response header value case-insensitively.

        Args:
            name: Header name.
            default: Value returned when the header is missing.

        Returns:
            Header value or ``default``.
        """
        return cast("str | None", self._response.headers.get(name, default))


class Httpx2Transport:
    """Default async HTTP transport backed by ``httpx2.AsyncClient``.

    Configures connection pooling suitable for transactional email API
    workloads (100 max connections, 20 keep-alive connections, 30s expiry). An
    optional ``transport`` (such as ``httpx2.MockTransport``) may be supplied
    at initialization for testing or custom TLS/proxy routing.
    """

    __slots__ = ("_client", "_client_transport")

    def __init__(self, transport: "httpx2.AsyncBaseTransport | None" = None) -> None:
        """Initialize the ``httpx2`` transport.

        Args:
            transport: Optional underlying ``httpx2.AsyncBaseTransport``.
        """
        ensure_httpx2()
        self._client: "httpx2.AsyncClient | None" = None
        self._client_transport = transport

    async def open(
        self,
        headers: "Mapping[str, str] | None" = None,
        timeout: float = 30.0,
        auth: tuple[str, str] | None = None,
        base_url: str | None = None,
    ) -> None:
        """Initialize the underlying ``httpx2.AsyncClient``.

        Args:
            headers: Default headers for all requests.
            timeout: Request timeout in seconds.
            auth: HTTP Basic Auth credentials as ``(username, password)``.
            base_url: Base URL prepended to relative request URLs.
        """
        if self._client is not None:
            return

        import httpx2

        limits = httpx2.Limits(max_connections=100, max_keepalive_connections=20, keepalive_expiry=30.0)
        client_kwargs: dict[str, Any] = {"timeout": timeout, "limits": limits}
        if self._client_transport is not None:
            client_kwargs["transport"] = self._client_transport
        if headers:
            client_kwargs["headers"] = dict(headers)
        if auth:
            client_kwargs["auth"] = auth
        if base_url:
            client_kwargs["base_url"] = base_url

        self._client = httpx2.AsyncClient(**client_kwargs)

    async def close(self) -> None:
        """Close the HTTP client and release pooled connections."""
        if self._client is not None:
            try:
                await self._client.aclose()
            finally:
                self._client = None

    async def post(
        self,
        url: str,
        *,
        json: dict[str, Any] | None = None,
        data: dict[str, Any] | None = None,
        files: list[tuple[str, tuple[str, bytes, str]]] | None = None,
        content: bytes | None = None,
        headers: "Mapping[str, str] | None" = None,
    ) -> Httpx2Response:
        """Send an HTTP POST request.

        Args:
            url: Absolute URL, or relative path when ``base_url`` is configured.
            json: Dictionary serialized as JSON body.
            data: Dictionary sent as form-data body.
            files: List of ``(field_name, (filename, content, content_type))`` tuples.
            content: Pre-serialized raw bytes transmitted verbatim.
            headers: Per-request headers merged over default headers.

        Returns:
            Wrapped :class:`Httpx2Response`.

        Raises:
            RuntimeError: If called before :meth:`open`.
            EmailConnectionError: If connection, timeout, or transport I/O fails.
        """
        if self._client is None:
            msg = "Transport not initialized. Call open() first."
            raise RuntimeError(msg)

        import httpx2

        post_kwargs: dict[str, Any] = {"headers": dict(headers) if headers else None}
        if content is not None:
            post_kwargs["content"] = content
        else:
            post_kwargs["json"] = json
            post_kwargs["data"] = data
            post_kwargs["files"] = files

        try:
            response = await self._client.post(url, **post_kwargs)
            return Httpx2Response(response)
        except httpx2.TimeoutException as exc:
            msg = f"Request timed out: {exc}"
            raise EmailConnectionError(msg) from exc
        except httpx2.TransportError as exc:
            msg = f"Connection failed: {exc}"
            raise EmailConnectionError(msg) from exc

    async def __aenter__(self) -> Self:
        """Enter the async context manager."""
        return self

    async def __aexit__(
        self, exc_type: type[BaseException] | None, exc_val: BaseException | None, exc_tb: object
    ) -> None:
        """Exit the async context manager and close resources."""
        await self.close()
