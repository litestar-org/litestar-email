"""Shared base classes for ``httpx`` and ``httpx2`` async HTTP transports."""

from abc import ABC, abstractmethod
from importlib import import_module
from typing import TYPE_CHECKING, Any, ClassVar, Generic, Self, TypeVar

from litestar_email.exceptions import EmailConnectionError

if TYPE_CHECKING:
    from collections.abc import Mapping

__all__ = ("_BaseHttpxResponse", "_BaseHttpxTransport")


class _BaseHttpxResponse:
    """Shared response wrapper conforming to :class:`~litestar_email.transports.base.HTTPResponse`."""

    __slots__ = ("_response",)

    def __init__(self, response: Any) -> None:
        """Initialize with an ``httpx`` or ``httpx2`` response instance.

        Args:
            response: The underlying response instance to wrap.
        """
        self._response = response

    @property
    def status_code(self) -> int:
        """HTTP status code."""
        return int(self._response.status_code)

    async def text(self) -> str:
        """Return the decoded response body as text.

        Async for protocol compatibility; responses are already read.
        """
        return str(self._response.text)

    def get_header(self, name: str, default: str | None = None) -> str | None:
        """Return a response header value case-insensitively.

        Args:
            name: Header name.
            default: Value returned when the header is missing.

        Returns:
            Header value or ``default``.
        """
        value = self._response.headers.get(name, default)
        return default if value is None else str(value)


ResponseT = TypeVar("ResponseT", bound=_BaseHttpxResponse)


class _BaseHttpxTransport(ABC, Generic[ResponseT]):
    """Shared async HTTP transport backed by an ``httpx``-compatible ``AsyncClient``.

    Configures connection pooling suitable for transactional email API
    workloads (100 max connections, 20 keep-alive connections, 30s expiry). An
    optional ``transport`` (such as ``MockTransport``) may be supplied at
    initialization for testing or custom TLS/proxy routing.
    """

    __slots__ = ("_client", "_client_transport")

    _module_name: ClassVar[str]

    def __init__(self, transport: Any = None) -> None:
        """Initialize the transport with an optional underlying client transport.

        Args:
            transport: Optional underlying ``AsyncBaseTransport`` instance.
        """
        self._client: Any = None
        self._client_transport = transport

    async def open(
        self,
        headers: "Mapping[str, str] | None" = None,
        timeout: float = 30.0,
        auth: tuple[str, str] | None = None,
        base_url: str | None = None,
    ) -> None:
        """Initialize the underlying ``AsyncClient``.

        Args:
            headers: Default headers for all requests.
            timeout: Request timeout in seconds.
            auth: HTTP Basic Auth credentials as ``(username, password)``.
            base_url: Base URL prepended to relative request URLs.
        """
        if self._client is not None:
            return

        client_mod = import_module(self._module_name)
        limits = client_mod.Limits(max_connections=100, max_keepalive_connections=20, keepalive_expiry=30.0)
        client_kwargs: dict[str, Any] = {"timeout": timeout, "limits": limits}
        if self._client_transport is not None:
            client_kwargs["transport"] = self._client_transport
        if headers:
            client_kwargs["headers"] = dict(headers)
        if auth:
            client_kwargs["auth"] = auth
        if base_url:
            client_kwargs["base_url"] = base_url

        self._client = client_mod.AsyncClient(**client_kwargs)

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
    ) -> ResponseT:
        """Send an HTTP POST request.

        Args:
            url: Absolute URL, or relative path when ``base_url`` is configured.
            json: Dictionary serialized as JSON body.
            data: Dictionary sent as form-data body.
            files: List of ``(field_name, (filename, content, content_type))`` tuples.
            content: Pre-serialized raw bytes transmitted verbatim.
            headers: Per-request headers merged over default headers.

        Returns:
            Wrapped response object.

        Raises:
            RuntimeError: If called before :meth:`open`.
            EmailConnectionError: If connection, timeout, or transport I/O fails.
        """
        if self._client is None:
            msg = "Transport not initialized. Call open() first."
            raise RuntimeError(msg)

        client_mod = import_module(self._module_name)
        post_kwargs: dict[str, Any] = {"headers": dict(headers) if headers else None}
        if content is not None:
            post_kwargs["content"] = content
        else:
            post_kwargs["json"] = json
            post_kwargs["data"] = data
            post_kwargs["files"] = files

        try:
            response = await self._client.post(url, **post_kwargs)
        except client_mod.TimeoutException as exc:
            msg = f"Request timed out: {exc}"
            raise EmailConnectionError(msg) from exc
        except client_mod.TransportError as exc:
            msg = f"Connection failed: {exc}"
            raise EmailConnectionError(msg) from exc
        return self._wrap_response(response)

    async def __aenter__(self) -> Self:
        """Enter the async context manager."""
        return self

    async def __aexit__(
        self, exc_type: type[BaseException] | None, exc_val: BaseException | None, exc_tb: object
    ) -> None:
        """Exit the async context manager and close resources."""
        await self.close()

    @abstractmethod
    def _wrap_response(self, response: Any) -> ResponseT:
        """Wrap a raw client response in the concrete transport response class."""
