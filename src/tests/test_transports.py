"""Tests for HTTP transport layer."""

import json
from typing import Any, cast
from unittest.mock import AsyncMock, MagicMock, patch

import aiohttp
import httpx
import httpx2
import pytest
from aiohttp import web
from aiohttp.test_utils import TestServer

import litestar_email.transports as transports_module
from litestar_email.exceptions import EmailConnectionError, MissingDependencyError
from litestar_email.transports import (
    AiohttpResponse,
    AiohttpTransport,
    Httpx2Response,
    Httpx2Transport,
    HttpxResponse,
    HttpxTransport,
    get_transport,
)
from litestar_email.utils import dependencies

pytestmark = pytest.mark.anyio

_HTTPX_CASES = [
    pytest.param("httpx", httpx, HttpxTransport, HttpxResponse, id="httpx"),
    pytest.param("httpx2", httpx2, Httpx2Transport, Httpx2Response, id="httpx2"),
]


def _make_async_cm(response: MagicMock) -> MagicMock:
    """Wrap a mock response in an async context manager for ``aiohttp`` session.post."""
    cm = MagicMock()
    cm.__aenter__ = AsyncMock(return_value=response)
    cm.__aexit__ = AsyncMock(return_value=None)
    return cm


def test_get_transport_default() -> None:
    """Test get_transport returns HttpxTransport by default and keeps httpx2 distinct."""
    transport = get_transport()
    assert isinstance(transport, HttpxTransport)
    assert Httpx2Transport not in HttpxTransport.__mro__
    assert HttpxTransport not in Httpx2Transport.__mro__


@pytest.mark.parametrize(
    ("name", "expected_cls"), [("httpx", HttpxTransport), ("httpx2", Httpx2Transport), ("aiohttp", AiohttpTransport)]
)
def test_get_transport_by_name(name: str, expected_cls: type[Any]) -> None:
    """Test get_transport resolves httpx, httpx2, and aiohttp by name."""
    assert isinstance(get_transport(name), expected_cls)


def test_get_transport_unknown_raises() -> None:
    """Test get_transport raises ValueError for unknown transport."""
    with pytest.raises(ValueError, match="Unknown transport"):
        get_transport("unknown")


def test_get_transport_custom_class() -> None:
    """Test get_transport instantiates custom transport class."""

    class CustomTransport:
        """Custom transport for testing."""

        def __init__(self) -> None:
            self.initialized = True

    transport = get_transport(cast("Any", CustomTransport))
    assert isinstance(transport, CustomTransport)
    assert transport.initialized is True


@pytest.mark.parametrize(("pkg_name", "_client_mod", "transport_cls", "_response_cls"), _HTTPX_CASES)
def test_httpx_transport_requires_package(
    monkeypatch: pytest.MonkeyPatch, pkg_name: str, _client_mod: Any, transport_cls: type[Any], _response_cls: type[Any]
) -> None:
    """Test HttpxTransport and Httpx2Transport raise MissingDependencyError when their package is absent."""
    monkeypatch.setattr(dependencies, "_dependency_cache", {pkg_name: False})

    with pytest.raises(MissingDependencyError, match=rf"litestar-email\[{pkg_name}\]"):
        transport_cls()


@pytest.mark.parametrize(("_pkg_name", "_client_mod", "transport_cls", "_response_cls"), _HTTPX_CASES)
async def test_httpx_transport_open_close(
    _pkg_name: str, _client_mod: Any, transport_cls: type[Any], _response_cls: type[Any]
) -> None:
    """Test httpx-family transport open/close lifecycle and idempotent second open."""
    transport = transport_cls()
    initial_client = transport._client
    assert initial_client is None

    await transport.open(headers={"Authorization": "Bearer test"}, timeout=60.0)
    first_client = transport._client
    assert first_client is not None

    await transport.open()
    assert transport._client is first_client

    await transport.close()
    assert transport._client is None


@pytest.mark.parametrize(("_pkg_name", "_client_mod", "transport_cls", "_response_cls"), _HTTPX_CASES)
async def test_httpx_transport_context_manager(
    _pkg_name: str, _client_mod: Any, transport_cls: type[Any], _response_cls: type[Any]
) -> None:
    """Test httpx-family transport closes client when exiting async context."""
    async with transport_cls() as transport:
        await transport.open()
        assert transport._client is not None

    assert transport._client is None


@pytest.mark.parametrize(("_pkg_name", "_client_mod", "transport_cls", "_response_cls"), _HTTPX_CASES)
async def test_httpx_transport_post_not_initialized(
    _pkg_name: str, _client_mod: Any, transport_cls: type[Any], _response_cls: type[Any]
) -> None:
    """Test httpx-family transport post raises RuntimeError if not initialized."""
    transport = transport_cls()

    with pytest.raises(RuntimeError, match="Transport not initialized"):
        await transport.post("https://example.com", json={})


@pytest.mark.parametrize(("_pkg_name", "client_mod", "transport_cls", "response_cls"), _HTTPX_CASES)
async def test_httpx_transport_post_json_with_mock_transport(
    _pkg_name: str, client_mod: Any, transport_cls: type[Any], response_cls: type[Any]
) -> None:
    """Test httpx-family transport sends JSON payload through MockTransport."""
    captured: dict[str, Any] = {}

    def handler(request: Any) -> Any:
        captured["url"] = str(request.url)
        captured["auth"] = request.headers.get("authorization")
        captured["json"] = json.loads(request.content.decode("utf-8"))
        return client_mod.Response(200, text="OK", headers={"Content-Type": "application/json"})

    async with transport_cls(transport=client_mod.MockTransport(handler)) as transport:
        await transport.open(headers={"Authorization": "Bearer test"})
        response = await transport.post(
            "https://api.example.com/emails", json={"to": "test@example.com", "subject": "Test"}
        )

    assert isinstance(response, response_cls)
    assert response.status_code == 200
    assert await response.text() == "OK"
    assert captured["url"] == "https://api.example.com/emails"
    assert captured["auth"] == "Bearer test"
    assert captured["json"] == {"to": "test@example.com", "subject": "Test"}


@pytest.mark.parametrize(("_pkg_name", "client_mod", "transport_cls", "_response_cls"), _HTTPX_CASES)
async def test_httpx_transport_post_form_data_and_base_url(
    _pkg_name: str, client_mod: Any, transport_cls: type[Any], _response_cls: type[Any]
) -> None:
    """Test httpx-family transport supports form-data, files, auth, and base_url."""
    captured: dict[str, Any] = {}

    def handler(request: Any) -> Any:
        captured["url"] = str(request.url)
        captured["auth"] = request.headers.get("authorization")
        captured["content_type"] = request.headers.get("content-type", "")
        captured["body"] = request.content.decode("utf-8")
        return client_mod.Response(200, text="OK")

    async with transport_cls(transport=client_mod.MockTransport(handler)) as transport:
        await transport.open(auth=("api", "key-xxx"), base_url="https://api.mailgun.net")
        response = await transport.post(
            "/v3/domain/messages",
            data={"from": "sender@example.com", "to": "recipient@example.com"},
            files=[("attachment", ("file.txt", b"content", "text/plain"))],
        )

    assert response.status_code == 200
    assert captured["url"] == "https://api.mailgun.net/v3/domain/messages"
    assert captured["auth"].startswith("Basic ")
    assert "multipart/form-data" in captured["content_type"]
    assert "file.txt" in captured["body"]


@pytest.mark.parametrize(("_pkg_name", "client_mod", "transport_cls", "_response_cls"), _HTTPX_CASES)
@pytest.mark.parametrize(
    ("exc_attr", "detail", "match"),
    [
        ("ReadTimeout", "timed out", "Request timed out"),
        ("ConnectError", "connection refused", "Connection failed"),
        ("WriteError", "broken pipe", "Connection failed"),
    ],
)
async def test_httpx_transport_wraps_errors(
    _pkg_name: str,
    client_mod: Any,
    transport_cls: type[Any],
    _response_cls: type[Any],
    exc_attr: str,
    detail: str,
    match: str,
) -> None:
    """Test httpx-family transport wraps timeout and transport errors into EmailConnectionError."""
    exc = getattr(client_mod, exc_attr)(detail)

    def handler(_request: Any) -> Any:
        raise exc

    async with transport_cls(transport=client_mod.MockTransport(handler)) as transport:
        await transport.open()
        with pytest.raises(EmailConnectionError, match=match):
            await transport.post("https://api.example.com/emails", json={})


@pytest.mark.parametrize(("_pkg_name", "client_mod", "_transport_cls", "response_cls"), _HTTPX_CASES)
async def test_httpx_response_get_header(
    _pkg_name: str, client_mod: Any, _transport_cls: type[Any], response_cls: type[Any]
) -> None:
    """Test httpx-family response get_header method with case-insensitive lookup."""
    raw = client_mod.Response(429, text="Rate limited", headers={"Retry-After": "60", "Content-Type": "text/plain"})
    response = response_cls(raw)
    assert response.get_header("Retry-After") == "60"
    assert response.get_header("retry-after") == "60"
    assert response.get_header("Content-Type") == "text/plain"
    assert response.get_header("X-Missing") is None
    assert response.get_header("X-Missing", "default") == "default"


def test_aiohttp_transport_requires_aiohttp(monkeypatch: pytest.MonkeyPatch) -> None:
    """Test AiohttpTransport raises MissingDependencyError if aiohttp not installed."""
    monkeypatch.setattr(dependencies, "_dependency_cache", {"aiohttp": False})

    with pytest.raises(MissingDependencyError, match="aiohttp"):
        AiohttpTransport()


async def test_aiohttp_transport_open_close() -> None:
    """Test AiohttpTransport open/close lifecycle and idempotent second open."""
    transport = AiohttpTransport()
    initial_session = transport._session
    assert initial_session is None

    await transport.open(headers={"Authorization": "Bearer test"}, timeout=60.0)
    first_session = transport._session
    assert first_session is not None

    await transport.open()
    assert transport._session is first_session

    await transport.close()
    assert transport._session is None


async def test_aiohttp_transport_context_manager() -> None:
    """Test AiohttpTransport closes session after exiting async context."""
    async with AiohttpTransport() as transport:
        await transport.open()
        assert transport._session is not None

    assert transport._session is None


async def test_aiohttp_transport_post_not_initialized() -> None:
    """Test AiohttpTransport.post raises RuntimeError if not initialized."""
    transport = AiohttpTransport()

    with pytest.raises(RuntimeError, match="Transport not initialized"):
        await transport.post("https://example.com", json={})


async def test_aiohttp_transport_post_json() -> None:
    """Test AiohttpTransport.post reads body inside response context manager."""
    transport = AiohttpTransport()

    mock_response = MagicMock()
    mock_response.status = 200
    mock_response.headers = {"Content-Type": "application/json"}
    mock_response.text = AsyncMock(return_value="OK")
    response_cm = _make_async_cm(mock_response)

    with patch("aiohttp.ClientSession") as mock_session_class:
        mock_session = MagicMock()
        mock_session.post = MagicMock(return_value=response_cm)
        mock_session.close = AsyncMock()
        mock_session_class.return_value = mock_session

        await transport.open(headers={"Authorization": "Bearer test"})
        response = await transport.post("https://api.example.com/emails", json={"to": "test@example.com"})

    assert response.status_code == 200
    response_cm.__aenter__.assert_awaited_once()
    response_cm.__aexit__.assert_awaited_once()
    assert await response.text() == "OK"
    mock_response.text.assert_awaited_once()


async def test_aiohttp_transport_does_not_follow_redirects() -> None:
    """Test AiohttpTransport returns a redirect instead of replaying the POST as a GET."""
    followed: list[str] = []

    async def redirect(_request: web.Request) -> web.Response:
        return web.Response(status=301, headers={"Location": "/target"})

    async def target(request: web.Request) -> web.Response:
        followed.append(request.method)
        return web.Response(status=200)

    app = web.Application()
    app.router.add_post("/emails", redirect)
    app.router.add_route("*", "/target", target)

    async with TestServer(app) as server, AiohttpTransport() as transport:
        await transport.open()
        response = await transport.post(str(server.make_url("/emails")), json={"to": "user@example.com"})

    assert response.status_code == 301
    assert followed == []


@pytest.mark.parametrize(
    ("exc", "match"),
    [
        (TimeoutError("deadline exceeded"), "Request timed out"),
        (aiohttp.ClientError("network error"), "Connection failed"),
    ],
)
async def test_aiohttp_transport_wraps_errors(exc: Exception, match: str) -> None:
    """Test AiohttpTransport wraps timeout and client errors into EmailConnectionError."""
    transport = AiohttpTransport()

    failing_cm = MagicMock()
    failing_cm.__aenter__ = AsyncMock(side_effect=exc)
    failing_cm.__aexit__ = AsyncMock(return_value=None)

    with patch("aiohttp.ClientSession") as mock_session_class:
        mock_session = MagicMock()
        mock_session.post = MagicMock(return_value=failing_cm)
        mock_session.close = AsyncMock()
        mock_session_class.return_value = mock_session

        await transport.open()
        with pytest.raises(EmailConnectionError, match=match):
            await transport.post("https://api.example.com/emails", json={})


async def test_aiohttp_response_lazy_reading() -> None:
    """Test AiohttpResponse reads body lazily and caches result when built directly."""
    mock_response = MagicMock()
    mock_response.status = 200
    mock_response.headers = {"Content-Type": "text/plain"}
    mock_response.text = AsyncMock(return_value="Body content")

    response = AiohttpResponse(mock_response)

    body1 = await response.text()
    assert body1 == "Body content"
    mock_response.text.assert_called_once()

    body2 = await response.text()
    assert body2 == "Body content"
    mock_response.text.assert_called_once()


async def test_aiohttp_response_get_header() -> None:
    """Test AiohttpResponse.get_header method."""
    mock_response = MagicMock()
    mock_response.status = 429
    mock_response.headers = {"Retry-After": "60", "Content-Type": "text/plain"}
    mock_response.text = AsyncMock(return_value="Rate limited")

    response = AiohttpResponse(mock_response)
    assert response.get_header("Retry-After") == "60"
    assert response.get_header("Content-Type") == "text/plain"
    assert response.get_header("X-Missing") is None
    assert response.get_header("X-Missing", "default") == "default"


async def test_aiohttp_transport_with_auth() -> None:
    """Test AiohttpTransport encodes HTTP Basic Auth header without BasicAuth deprecation."""
    transport = AiohttpTransport()

    mock_response = MagicMock()
    mock_response.status = 200
    mock_response.headers = {}
    mock_response.text = AsyncMock(return_value="OK")
    response_cm = _make_async_cm(mock_response)

    with patch("aiohttp.ClientSession") as mock_session_class:
        mock_session = MagicMock()
        mock_session.post = MagicMock(return_value=response_cm)
        mock_session.close = AsyncMock()
        mock_session_class.return_value = mock_session

        await transport.open(auth=("api", "key-xxx"), base_url="https://api.mailgun.net/")

        auth_header = transport._auth_header
        assert auth_header is not None
        assert auth_header.startswith("Basic ")
        assert transport._base_url == "https://api.mailgun.net"

        await transport.post("/v3/domain/messages", json={})
        sent_headers = mock_session.post.call_args.kwargs["headers"]
        assert sent_headers["Authorization"] == auth_header

        await transport.close()
        closed_auth = transport._auth_header
        closed_base = transport._base_url
        assert closed_auth is None
        assert closed_base is None


@pytest.mark.parametrize(
    "attr",
    ["HttpxTransport", "HttpxResponse", "Httpx2Transport", "Httpx2Response", "AiohttpTransport", "AiohttpResponse"],
)
def test_lazy_imports(attr: str) -> None:
    """Test transport classes and responses are lazily exported."""
    assert getattr(transports_module, attr) is not None


def test_lazy_import_unknown_raises() -> None:
    """Test accessing unknown attribute raises AttributeError."""
    with pytest.raises(AttributeError, match="has no attribute"):
        _ = transports_module.UnknownClass
