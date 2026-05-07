"""Tests for the Devin API client wrapper."""

from __future__ import annotations

import httpx
import pytest
import respx

from devin_telegram_bot.devin_client import DevinAPIError, DevinClient

BASE_URL = "https://api.devin.ai"


@pytest.fixture
def client() -> DevinClient:
    return DevinClient(api_key="apk_user_test", base_url=BASE_URL)


@respx.mock
async def test_create_session_sends_prompt_and_parses_response(client: DevinClient) -> None:
    route = respx.post(f"{BASE_URL}/v1/sessions").mock(
        return_value=httpx.Response(
            200,
            json={
                "session_id": "devin-abc",
                "url": "https://app.devin.ai/sessions/abc",
                "is_new_session": True,
            },
        )
    )

    result = await client.create_session(prompt="hello", title="t", tags=["telegram-bot"])

    assert route.called
    request_payload = route.calls.last.request.read().decode()
    assert '"prompt":"hello"' in request_payload
    assert '"title":"t"' in request_payload
    assert '"telegram-bot"' in request_payload
    assert result.session_id == "devin-abc"
    assert result.url == "https://app.devin.ai/sessions/abc"
    assert result.is_new_session is True

    await client.aclose()


@respx.mock
async def test_create_session_passes_optional_settings(client: DevinClient) -> None:
    import json

    route = respx.post(f"{BASE_URL}/v1/sessions").mock(
        return_value=httpx.Response(
            200,
            json={"session_id": "devin-xyz", "url": "https://app.devin.ai/sessions/xyz"},
        )
    )

    await client.create_session(
        prompt="hello",
        snapshot_id="snap-1",
        playbook_id="pb-2",
        max_acu_limit=5,
    )

    assert route.called
    payload = json.loads(route.calls.last.request.read().decode())
    assert payload["snapshot_id"] == "snap-1"
    assert payload["playbook_id"] == "pb-2"
    assert payload["max_acu_limit"] == 5

    await client.aclose()


@respx.mock
async def test_create_session_omits_optional_fields_when_unset(client: DevinClient) -> None:
    import json

    route = respx.post(f"{BASE_URL}/v1/sessions").mock(
        return_value=httpx.Response(
            200,
            json={"session_id": "devin-xyz", "url": "https://app.devin.ai/sessions/xyz"},
        )
    )

    await client.create_session(prompt="hello")

    payload = json.loads(route.calls.last.request.read().decode())
    assert "snapshot_id" not in payload
    assert "playbook_id" not in payload
    assert "max_acu_limit" not in payload

    await client.aclose()


@respx.mock
async def test_get_session_parses_messages(client: DevinClient) -> None:
    respx.get(f"{BASE_URL}/v1/sessions/devin-abc").mock(
        return_value=httpx.Response(
            200,
            json={
                "session_id": "devin-abc",
                "status": "running",
                "status_enum": "working",
                "title": "demo",
                "created_at": "2026-01-01T00:00:00Z",
                "updated_at": "2026-01-01T00:00:00Z",
                "messages": [
                    {
                        "event_id": "e1",
                        "type": "user_message",
                        "message": "hi",
                        "timestamp": "2026-01-01T00:00:00Z",
                    },
                    {
                        "event_id": "e2",
                        "type": "devin_message",
                        "message": "hello back",
                        "timestamp": "2026-01-01T00:00:01Z",
                        "origin": "devin",
                    },
                ],
            },
        )
    )

    details = await client.get_session("devin-abc")

    assert details.session_id == "devin-abc"
    assert details.status == "running"
    assert [m.event_id for m in details.messages] == ["e1", "e2"]
    assert details.messages[1].type == "devin_message"

    await client.aclose()


@respx.mock
async def test_send_message_returns_none_on_empty_body(client: DevinClient) -> None:
    respx.post(f"{BASE_URL}/v1/sessions/devin-abc/message").mock(
        return_value=httpx.Response(200, content=b"")
    )

    result = await client.send_message("devin-abc", "ping")

    assert result is None

    await client.aclose()


@respx.mock
async def test_send_message_returns_detail_dict(client: DevinClient) -> None:
    respx.post(f"{BASE_URL}/v1/sessions/devin-abc/message").mock(
        return_value=httpx.Response(200, json={"detail": "session is suspended"})
    )

    result = await client.send_message("devin-abc", "ping")

    assert result == {"detail": "session is suspended"}

    await client.aclose()


@respx.mock
async def test_error_response_raises(client: DevinClient) -> None:
    respx.post(f"{BASE_URL}/v1/sessions").mock(
        return_value=httpx.Response(401, text="unauthorized")
    )

    with pytest.raises(DevinAPIError) as exc_info:
        await client.create_session(prompt="hi")

    assert exc_info.value.status_code == 401

    await client.aclose()
