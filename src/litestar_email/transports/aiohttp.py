"""HTTP transport implementation using aiohttp.

Alternative HTTP transport for applications that already depend on ``aiohttp``.
Install with ``pip install litestar-email[aiohttp]``.
"""

import base64
from typing import TYPE_CHECKING, Any, Self

from litestar_email.exceptions import EmailConnectionError
from litestar_email.utils.module_loader import ensure_aiohttp

if TYPE_CHECKING:
    from collections.abc import Mapping

    import aiohttp

__all__ = ("AiohttpResponse", "AiohttpTransport")


class AiohttpResponse:
    """Response wrapper for ``aiohttp`` responses conforming to :class:`HTTPResponse`.

    When created via :meth:`AiohttpTransport.post`, the response body is read
    inside the request context manager so connections are released back to the
    pool immediately even when callers skip :meth:`text` on 2xx responses. When
    constructed directly with an unread ``ClientResponse``, :meth:`text` reads
    lazily once and caches the result.
    """

    __slots__ = ("_headers", "_response", "_status_code", "_text_cache")

    def __init__(self, response: "aiohttp.ClientResponse", *, body_text: str | None = None) -> None:
        """Initialize with an ``aiohttp.ClientResponse``.

        Args:
            response: The ``aiohttp.ClientResponse`` object to wrap.
            body_text: Optional pre-read decoded response body.
        """
        self._response: "aiohttp.ClientResponse | None" = None if body_text is not None else response
        self._status_code = response.status
        self._headers = response.headers
        self._text_cache = body_text

    @property
    def status_code(self) -> int:
        """HTTP status code."""
        return self._status_code

    async def text(self) -> str:
        """Return the decoded response body as text, caching after first read."""
        if self._text_cache is None:
            if self._response is None:
                return ""
            self._text_cache = await self._response.text()
            self._response = None
        return self._text_cache

    def get_header(self, name: str, default: str | None = None) -> str | None:
        """Return a response header value case-insensitively.

        Args:
            name: Header name.
            default: Value returned when the header is missing.

        Returns:
            Header value or ``default``.
        """
        return self._headers.get(name, default)


class AiohttpTransport:
    """Alternative async HTTP transport backed by ``aiohttp.ClientSession``."""

    __slots__ = ("_auth_header", "_base_url", "_session")

    def __init__(self) -> None:
        """Initialize the ``aiohttp`` transport."""
        ensure_aiohttp()
        self._session: "aiohttp.ClientSession | None" = None
        self._auth_header: str | None = None
        self._base_url: str | None = None

    async def open(
        self,
        headers: "Mapping[str, str] | None" = None,
        timeout: float = 30.0,
        auth: tuple[str, str] | None = None,
        base_url: str | None = None,
    ) -> None:
        """Initialize the ``aiohttp.ClientSession`` and TCP connection pool.

        Args:
            headers: Default headers for all requests.
            timeout: Request timeout in seconds.
            auth: HTTP Basic Auth credentials as ``(username, password)``.
            base_url: Base URL prepended to relative request URLs.
        """
        if self._session is not None:
            return

        import aiohttp

        connector = aiohttp.TCPConnector(limit=100, limit_per_host=10, keepalive_timeout=30.0)
        session_kwargs: dict[str, Any] = {"timeout": aiohttp.ClientTimeout(total=timeout), "connector": connector}
        if headers:
            session_kwargs["headers"] = dict(headers)
        if auth:
            encoded = base64.b64encode(f"{auth[0]}:{auth[1]}".encode("latin1")).decode("ascii")
            self._auth_header = f"Basic {encoded}"
        if base_url:
            self._base_url = base_url.rstrip("/")

        self._session = aiohttp.ClientSession(**session_kwargs)

    async def close(self) -> None:
        """Close the HTTP session and clear stored configuration state."""
        try:
            if self._session is not None:
                await self._session.close()
        finally:
            self._session = None
            self._auth_header = None
            self._base_url = None

    async def post(
        self,
        url: str,
        *,
        json: dict[str, Any] | None = None,
        data: dict[str, Any] | None = None,
        files: list[tuple[str, tuple[str, bytes, str]]] | None = None,
        content: bytes | None = None,
        headers: "Mapping[str, str] | None" = None,
    ) -> AiohttpResponse:
        """Send an HTTP POST request and release the response connection.

        Redirects are returned as-is, matching the ``httpx`` transports.

        Args:
            url: Absolute URL, or relative path when ``base_url`` is configured.
            json: Dictionary serialized as JSON body.
            data: Dictionary sent as form-data body.
            files: List of ``(field_name, (filename, content, content_type))`` tuples.
            content: Pre-serialized raw bytes transmitted verbatim.
            headers: Per-request headers merged over default headers.

        Returns:
            Wrapped :class:`AiohttpResponse` with pre-read text body.

        Raises:
            RuntimeError: If called before :meth:`open`.
            EmailConnectionError: If connection, timeout, or client I/O fails.
        """
        if self._session is None:
            msg = "Transport not initialized. Call open() first."
            raise RuntimeError(msg)

        import aiohttp

        full_url = url
        if self._base_url and not url.startswith(("http://", "https://")):
            full_url = f"{self._base_url}/{url.lstrip('/')}"

        request_kwargs: dict[str, Any] = {"allow_redirects": False}
        merged_headers: dict[str, str] = {}
        if self._auth_header is not None:
            merged_headers["Authorization"] = self._auth_header
        if headers:
            merged_headers.update(headers)
        if merged_headers:
            request_kwargs["headers"] = merged_headers

        if content is not None:
            request_kwargs["data"] = content
        elif json is not None:
            request_kwargs["json"] = json
        elif data is not None or files is not None:
            request_kwargs["data"] = self._build_form_data(data, files)

        try:
            async with self._session.post(full_url, **request_kwargs) as response:
                body_text = await response.text()
                return AiohttpResponse(response, body_text=body_text)
        except TimeoutError as exc:
            msg = f"Request timed out: {exc}"
            raise EmailConnectionError(msg) from exc
        except aiohttp.ClientError as exc:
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

    @staticmethod
    def _build_form_data(
        data: dict[str, Any] | None, files: list[tuple[str, tuple[str, bytes, str]]] | None
    ) -> "aiohttp.FormData":
        """Build ``aiohttp.FormData`` from field mappings and attachment tuples."""
        import aiohttp

        form_data = aiohttp.FormData()
        if data:
            for key, value in data.items():
                if isinstance(value, list):
                    for item in value:
                        form_data.add_field(key, str(item))
                else:
                    form_data.add_field(key, str(value))

        if files:
            for field_name, (filename, content, content_type) in files:
                form_data.add_field(field_name, content, filename=filename, content_type=content_type)

        return form_data
