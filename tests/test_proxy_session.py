"""Tests for the proxy-aware aiogram session."""

from __future__ import annotations

import pytest
from aiohttp_socks import ProxyConnector

from devin_telegram_bot.proxy_session import ProxyAiohttpSession


@pytest.mark.parametrize(
    "url",
    [
        "http://proxy.example.com:8080",
        "socks4://10.0.0.1:1080",
        "socks5://user:pass@127.0.0.1:1080",
        "socks5h://127.0.0.1:1080",
    ],
)
async def test_create_session_uses_proxy_connector(url: str) -> None:
    session = ProxyAiohttpSession(url)
    try:
        client = await session.create_session()
        assert isinstance(client.connector, ProxyConnector)
    finally:
        await session.close()


def test_socks5h_is_normalized_to_socks5() -> None:
    session = ProxyAiohttpSession("socks5h://127.0.0.1:1080")
    assert session._proxy_url == "socks5://127.0.0.1:1080"
