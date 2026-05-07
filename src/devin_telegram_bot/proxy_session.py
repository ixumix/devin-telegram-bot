"""aiogram session that routes Telegram traffic through an aiohttp_socks proxy.

aiogram's stock ``AiohttpSession`` only supports HTTP proxies (passed to each
request via aiohttp's ``proxy=`` kwarg). To support SOCKS4/SOCKS5 — which is
what most VPN-replacement proxies expose — we replace the underlying
``aiohttp.ClientSession`` with one that uses ``aiohttp_socks.ProxyConnector``.

The accepted schemes are ``http://``, ``socks4://``, ``socks5://`` and
``socks5h://`` (the last is normalized to ``socks5`` because ``aiohttp_socks``
already does remote DNS resolution for SOCKS5).
"""

from __future__ import annotations

import sys
from typing import Any
from urllib.parse import urlparse, urlunparse

import aiohttp
from aiogram import __version__ as aiogram_version
from aiogram.client.session.aiohttp import AiohttpSession
from aiohttp import ClientSession
from aiohttp_socks import ProxyConnector

# Match aiogram's default User-Agent string format:
#   "Python/{major}.{minor} aiohttp/{version} aiogram/{version}"
# We reconstruct it locally so we don't depend on aiohttp/aiogram private re-exports.
_USER_AGENT = (
    f"Python/{sys.version_info[0]}.{sys.version_info[1]} "
    f"aiohttp/{aiohttp.__version__} aiogram/{aiogram_version}"
)


def _normalize_proxy_url(url: str) -> str:
    """Normalize ``socks5h://`` to ``socks5://`` for ``aiohttp_socks``."""
    parsed = urlparse(url)
    if parsed.scheme.lower() == "socks5h":
        return urlunparse(parsed._replace(scheme="socks5"))
    return url


class ProxyAiohttpSession(AiohttpSession):
    """``AiohttpSession`` whose ClientSession is built on top of a ``ProxyConnector``."""

    def __init__(self, proxy_url: str, **kwargs: Any) -> None:
        super().__init__(**kwargs)
        self._proxy_url = _normalize_proxy_url(proxy_url)

    async def create_session(self) -> ClientSession:
        if self._should_reset_connector:
            await self.close()

        if self._session is None or self._session.closed:
            self._session = ClientSession(
                connector=ProxyConnector.from_url(self._proxy_url),
                headers={"User-Agent": _USER_AGENT},
            )
            self._should_reset_connector = False

        return self._session
