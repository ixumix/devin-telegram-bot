"""Tests for environment-based config loading."""

from __future__ import annotations

import pytest

from devin_telegram_bot.config import load_config


def test_minimum_env(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("TELEGRAM_BOT_TOKEN", "tg")
    monkeypatch.setenv("DEVIN_API_KEY", "apk_user_x")
    monkeypatch.delenv("ALLOWED_TELEGRAM_USER_IDS", raising=False)
    monkeypatch.delenv("DEVIN_API_BASE_URL", raising=False)
    monkeypatch.delenv("DEVIN_SESSION_TAG", raising=False)
    monkeypatch.delenv("POLL_INTERVAL_SECONDS", raising=False)
    monkeypatch.delenv("SESSION_STORE_PATH", raising=False)

    cfg = load_config(env_file=None)

    assert cfg.telegram_bot_token == "tg"
    assert cfg.devin_api_key == "apk_user_x"
    assert cfg.devin_api_base_url == "https://api.devin.ai"
    assert cfg.poll_interval_seconds == 5.0
    assert cfg.allow_all_users is True
    assert cfg.devin_session_tag == "telegram-bot"


def test_allowed_users_parsed(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("TELEGRAM_BOT_TOKEN", "tg")
    monkeypatch.setenv("DEVIN_API_KEY", "apk_user_x")
    monkeypatch.setenv("ALLOWED_TELEGRAM_USER_IDS", " 1, 2 ,3 ")

    cfg = load_config(env_file=None)

    assert cfg.allowed_telegram_user_ids == frozenset({1, 2, 3})
    assert cfg.is_user_allowed(2) is True
    assert cfg.is_user_allowed(99) is False


def test_invalid_user_id_raises(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("TELEGRAM_BOT_TOKEN", "tg")
    monkeypatch.setenv("DEVIN_API_KEY", "apk_user_x")
    monkeypatch.setenv("ALLOWED_TELEGRAM_USER_IDS", "1,abc")

    with pytest.raises(ValueError):
        load_config(env_file=None)


def test_missing_required_token_raises(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("TELEGRAM_BOT_TOKEN", raising=False)
    monkeypatch.setenv("DEVIN_API_KEY", "apk_user_x")

    with pytest.raises(RuntimeError):
        load_config(env_file=None)


@pytest.mark.parametrize(
    "url",
    [
        "http://proxy.example.com:8080",
        "http://user:pass@proxy.example.com:8080",
        "socks4://10.0.0.1:1080",
        "socks5://user:pass@127.0.0.1:1080",
        "socks5h://127.0.0.1:1080",
    ],
)
def test_supported_proxy_schemes_accepted(monkeypatch: pytest.MonkeyPatch, url: str) -> None:
    monkeypatch.setenv("TELEGRAM_BOT_TOKEN", "tg")
    monkeypatch.setenv("DEVIN_API_KEY", "apk_user_x")
    monkeypatch.setenv("TELEGRAM_PROXY_URL", url)

    cfg = load_config(env_file=None)
    assert cfg.telegram_proxy_url == url


def test_proxy_url_is_optional(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("TELEGRAM_BOT_TOKEN", "tg")
    monkeypatch.setenv("DEVIN_API_KEY", "apk_user_x")
    monkeypatch.delenv("TELEGRAM_PROXY_URL", raising=False)

    cfg = load_config(env_file=None)
    assert cfg.telegram_proxy_url is None


def test_blank_proxy_url_treated_as_missing(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("TELEGRAM_BOT_TOKEN", "tg")
    monkeypatch.setenv("DEVIN_API_KEY", "apk_user_x")
    monkeypatch.setenv("TELEGRAM_PROXY_URL", "   ")

    cfg = load_config(env_file=None)
    assert cfg.telegram_proxy_url is None


@pytest.mark.parametrize(
    "url",
    [
        "ftp://proxy.example.com:21",
        "tcp://1.2.3.4:1080",
        "proxy.example.com:8080",
        "socks://1.2.3.4:1080",
        "https://proxy.example.com:8443",
    ],
)
def test_unsupported_proxy_schemes_rejected(monkeypatch: pytest.MonkeyPatch, url: str) -> None:
    monkeypatch.setenv("TELEGRAM_BOT_TOKEN", "tg")
    monkeypatch.setenv("DEVIN_API_KEY", "apk_user_x")
    monkeypatch.setenv("TELEGRAM_PROXY_URL", url)

    with pytest.raises(ValueError):
        load_config(env_file=None)


def test_proxy_url_without_host_rejected(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("TELEGRAM_BOT_TOKEN", "tg")
    monkeypatch.setenv("DEVIN_API_KEY", "apk_user_x")
    monkeypatch.setenv("TELEGRAM_PROXY_URL", "socks5://")

    with pytest.raises(ValueError):
        load_config(env_file=None)
