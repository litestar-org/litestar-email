"""Tests for per-request headers in HTTP transports."""

from typing import Any
from unittest.mock import AsyncMock, MagicMock, patch

import httpx
import httpx2
import pytest

from litestar_email.transports.aiohttp import AiohttpTransport
from litestar_email.transports.httpx import HttpxTransport
from litestar_email.transports.httpx2 import Httpx2Transport

pytestmark = pytest.mark.anyio


def _make_async_cm(response: MagicMock) -> MagicMock:
    """Wrap a mock ``aiohttp`` response in an async context manager."""
    cm = MagicMock()
    cm.__aenter__ = AsyncMock(return_value=response)
    cm.__aexit__ = AsyncMock(return_value=None)
    return cm


@pytest.mark.parametrize(("client_mod", "transport_cls"), [(httpx, HttpxTransport), (httpx2, Httpx2Transport)])
async def test_httpx_transport_post_with_custom_headers(client_mod: Any, transport_cls: type[Any]) -> None:
    """Test httpx-family transport ``post`` forwards per-request headers."""
    captured: dict[str, Any] = {}

    def handler(request: Any) -> Any:
        captured["headers"] = dict(request.headers)
        return client_mod.Response(200, text="OK")

    transport = transport_cls(transport=client_mod.MockTransport(handler))
    await transport.open(headers={"X-Default": "default-value"})
    try:
        response = await transport.post(
            "https://api.example.com", json={"key": "value"}, headers={"X-Custom-Header": "custom-value"}
        )
    finally:
        await transport.close()

    assert response.status_code == 200
    assert captured["headers"]["x-custom-header"] == "custom-value"
    assert captured["headers"]["x-default"] == "default-value"


async def test_aiohttp_transport_post_with_custom_headers() -> None:
    """Test ``AiohttpTransport.post`` forwards per-request headers."""
    transport = AiohttpTransport()
    mock_response = MagicMock()
    mock_response.status = 200
    mock_response.headers = {}
    mock_response.text = AsyncMock(return_value="OK")

    with patch("aiohttp.ClientSession") as mock_session_class:
        mock_session = MagicMock()
        mock_session.post = MagicMock(return_value=_make_async_cm(mock_response))
        mock_session.close = AsyncMock()
        mock_session_class.return_value = mock_session

        await transport.open()
        custom_headers = {"X-Custom-Header": "custom-value"}
        await transport.post("https://api.example.com", json={"key": "value"}, headers=custom_headers)

        _args, kwargs = mock_session.post.call_args
        assert kwargs.get("headers") == custom_headers
