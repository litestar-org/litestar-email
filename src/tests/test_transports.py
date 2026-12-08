"""Tests for HTTP transport layer."""

import json
from typing import Any, cast
from unittest.mock import AsyncMock, MagicMock, patch

import aiohttp
import httpx2
import pytest

import litestar_email.transports as transports_module
from litestar_email.exceptions import EmailConnectionError, MissingDependencyError
from litestar_email.transports import AiohttpResponse, AiohttpTransport, Httpx2Response, Httpx2Transport, get_transport
from litestar_email.utils import dependencies

pytestmark = pytest.mark.anyio


def _make_async_cm(response: MagicMock) -> MagicMock:
    """Wrap a mock response in an async context manager for ``aiohttp`` session.post."""
    cm = MagicMock()
    cm.__aenter__ = AsyncMock(return_value=response)
    cm.__aexit__ = AsyncMock(return_value=None)
    return cm


def test_get_transport_default() -> None:
    """Test get_transport returns Httpx2Transport by default."""
    transport = get_transport()
    assert isinstance(transport, Httpx2Transport)


def test_get_transport_httpx2_explicit() -> None:
    """Test get_transport with explicit httpx2."""
    transport = get_transport("httpx2")
    assert isinstance(transport, Httpx2Transport)


def test_get_transport_aiohttp() -> None:
    """Test get_transport with aiohttp."""
    transport = get_transport("aiohttp")
    assert isinstance(transport, AiohttpTransport)


def test_get_transport_unknown_raises() -> None:
    """Test get_transport raises ValueError for unknown transport."""
    with pytest.raises(ValueError, match="Unknown transport"):
        get_transport("unknown")


def test_get_transport_legacy_httpx_rejected() -> None:
    """Test get_transport rejects legacy httpx string after httpx2 cutover."""
    with pytest.raises(ValueError, match="Unknown transport"):
        get_transport("httpx")


def test_get_transport_custom_class() -> None:
    """Test get_transport instantiates custom transport class."""

    class CustomTransport:
        """Custom transport for testing."""

        def __init__(self) -> None:
            self.initialized = True

    transport = get_transport(cast("Any", CustomTransport))
    assert isinstance(transport, CustomTransport)
    assert transport.initialized is True


def test_httpx2_transport_requires_httpx2(monkeypatch: pytest.MonkeyPatch) -> None:
    """Test Httpx2Transport raises MissingDependencyError if httpx2 is not installed."""
    monkeypatch.setattr(dependencies, "_dependency_cache", {"httpx2": False})

    with pytest.raises(MissingDependencyError, match="httpx2"):
        Httpx2Transport()


async def test_httpx2_transport_open_close() -> None:
    """Test Httpx2Transport open/close lifecycle and idempotent second open."""
    transport = Httpx2Transport()
    initial_client = transport._client
    assert initial_client is None

    await transport.open(headers={"Authorization": "Bearer test"}, timeout=60.0)
    first_client = transport._client
    assert first_client is not None

    await transport.open()
    assert transport._client is first_client

    await transport.close()
    assert transport._client is None


async def test_httpx2_transport_context_manager() -> None:
    """Test Httpx2Transport closes client when exiting async context."""
    async with Httpx2Transport() as transport:
        await transport.open()
        assert transport._client is not None

    assert transport._client is None


async def test_httpx2_transport_post_not_initialized() -> None:
    """Test Httpx2Transport.post raises RuntimeError if not initialized."""
    transport = Httpx2Transport()

    with pytest.raises(RuntimeError, match="Transport not initialized"):
        await transport.post("https://example.com", json={})


async def test_httpx2_transport_post_json_with_mock_transport() -> None:
    """Test Httpx2Transport.post sends JSON payload through httpx2.MockTransport."""
    captured: dict[str, Any] = {}

    def handler(request: httpx2.Request) -> httpx2.Response:
        captured["url"] = str(request.url)
        captured["auth"] = request.headers.get("authorization")
        captured["json"] = json.loads(request.content.decode("utf-8"))
        return httpx2.Response(200, text="OK", headers={"Content-Type": "application/json"})

    async with Httpx2Transport(transport=httpx2.MockTransport(handler)) as transport:
        await transport.open(headers={"Authorization": "Bearer test"})
        response = await transport.post(
            "https://api.example.com/emails", json={"to": "test@example.com", "subject": "Test"}
        )

    assert response.status_code == 200
    assert await response.text() == "OK"
    assert captured["url"] == "https://api.example.com/emails"
    assert captured["auth"] == "Bearer test"
    assert captured["json"] == {"to": "test@example.com", "subject": "Test"}


async def test_httpx2_transport_post_form_data_and_base_url() -> None:
    """Test Httpx2Transport.post supports form-data, files, auth, and base_url."""
    captured: dict[str, Any] = {}

    def handler(request: httpx2.Request) -> httpx2.Response:
        captured["url"] = str(request.url)
        captured["auth"] = request.headers.get("authorization")
        captured["content_type"] = request.headers.get("content-type", "")
        captured["body"] = request.content.decode("utf-8")
        return httpx2.Response(200, text="OK")

    async with Httpx2Transport(transport=httpx2.MockTransport(handler)) as transport:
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


@pytest.mark.parametrize(
    ("exc", "match"),
    [
        (httpx2.ReadTimeout("timed out"), "Request timed out"),
        (httpx2.ConnectError("connection refused"), "Connection failed"),
        (httpx2.WriteError("broken pipe"), "Connection failed"),
    ],
)
async def test_httpx2_transport_wraps_errors(exc: Exception, match: str) -> None:
    """Test Httpx2Transport wraps timeout and transport errors into EmailConnectionError."""

    def handler(_request: httpx2.Request) -> httpx2.Response:
        raise exc

    async with Httpx2Transport(transport=httpx2.MockTransport(handler)) as transport:
        await transport.open()
        with pytest.raises(EmailConnectionError, match=match):
            await transport.post("https://api.example.com/emails", json={})


async def test_httpx2_response_get_header() -> None:
    """Test Httpx2Response.get_header method with case-insensitive lookup."""
    raw = httpx2.Response(429, text="Rate limited", headers={"Retry-After": "60", "Content-Type": "text/plain"})
    response = Httpx2Response(raw)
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


@pytest.mark.parametrize("attr", ["Httpx2Transport", "Httpx2Response", "AiohttpTransport", "AiohttpResponse"])
def test_lazy_imports(attr: str) -> None:
    """Test transport classes and responses are lazily exported."""
    assert getattr(transports_module, attr) is not None


def test_lazy_import_unknown_raises() -> None:
    """Test accessing unknown attribute raises AttributeError."""
    with pytest.raises(AttributeError, match="has no attribute"):
        _ = transports_module.UnknownClass
