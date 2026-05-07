"""Async client for the Devin v1 REST API.

Docs: https://docs.devin.ai/api-reference/overview
"""

from __future__ import annotations

from dataclasses import dataclass
from types import TracebackType
from typing import Any

import httpx


class DevinAPIError(RuntimeError):
    """Raised when the Devin API returns an error response."""

    def __init__(self, status_code: int, body: str) -> None:
        super().__init__(f"Devin API error {status_code}: {body}")
        self.status_code = status_code
        self.body = body


@dataclass(frozen=True)
class SessionMessage:
    """A single message in a Devin session timeline."""

    event_id: str
    type: str
    message: str
    timestamp: str
    origin: str | None = None
    username: str | None = None
    user_id: str | None = None

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> SessionMessage:
        return cls(
            event_id=str(data["event_id"]),
            type=str(data["type"]),
            message=str(data.get("message", "")),
            timestamp=str(data["timestamp"]),
            origin=data.get("origin"),
            username=data.get("username"),
            user_id=data.get("user_id"),
        )


@dataclass(frozen=True)
class CreateSessionResult:
    session_id: str
    url: str
    is_new_session: bool | None = None


@dataclass(frozen=True)
class SessionDetails:
    session_id: str
    status: str
    status_enum: str | None
    title: str | None
    url: str | None
    messages: list[SessionMessage]


class DevinClient:
    """Thin async wrapper over the Devin v1 API endpoints we need."""

    def __init__(
        self,
        api_key: str,
        base_url: str = "https://api.devin.ai",
        timeout: float = 30.0,
        client: httpx.AsyncClient | None = None,
    ) -> None:
        self._base_url = base_url.rstrip("/")
        self._owns_client = client is None
        self._client = client or httpx.AsyncClient(
            base_url=self._base_url,
            headers={
                "Authorization": f"Bearer {api_key}",
                "Content-Type": "application/json",
            },
            timeout=timeout,
        )

    async def __aenter__(self) -> DevinClient:
        return self

    async def __aexit__(
        self,
        exc_type: type[BaseException] | None,
        exc: BaseException | None,
        tb: TracebackType | None,
    ) -> None:
        await self.aclose()

    async def aclose(self) -> None:
        if self._owns_client:
            await self._client.aclose()

    async def create_session(
        self,
        prompt: str,
        *,
        title: str | None = None,
        tags: list[str] | None = None,
        idempotent: bool = False,
        unlisted: bool = False,
        snapshot_id: str | None = None,
        playbook_id: str | None = None,
        max_acu_limit: int | None = None,
    ) -> CreateSessionResult:
        """Create a new Devin session. POST /v1/sessions."""
        payload: dict[str, Any] = {"prompt": prompt, "idempotent": idempotent, "unlisted": unlisted}
        if title is not None:
            payload["title"] = title
        if tags:
            payload["tags"] = tags
        if snapshot_id:
            payload["snapshot_id"] = snapshot_id
        if playbook_id:
            payload["playbook_id"] = playbook_id
        if max_acu_limit is not None:
            payload["max_acu_limit"] = max_acu_limit

        resp = await self._client.post("/v1/sessions", json=payload)
        self._raise_for_status(resp)
        data = resp.json()
        return CreateSessionResult(
            session_id=str(data["session_id"]),
            url=str(data["url"]),
            is_new_session=data.get("is_new_session"),
        )

    async def get_session(self, session_id: str) -> SessionDetails:
        """Retrieve session details including messages. GET /v1/sessions/{session_id}."""
        resp = await self._client.get(f"/v1/sessions/{session_id}")
        self._raise_for_status(resp)
        data = resp.json()
        messages_raw = data.get("messages") or []
        messages = [SessionMessage.from_dict(m) for m in messages_raw]
        return SessionDetails(
            session_id=str(data["session_id"]),
            status=str(data["status"]),
            status_enum=data.get("status_enum"),
            title=data.get("title"),
            url=data.get("url"),
            messages=messages,
        )

    async def send_message(self, session_id: str, message: str) -> dict[str, Any] | None:
        """Send a message to an existing session. POST /v1/sessions/{session_id}/message.

        Returns None on plain success, or a dict with a `detail` field if the session
        is in a state that prevents accepting the message (e.g. suspended).
        """
        resp = await self._client.post(
            f"/v1/sessions/{session_id}/message",
            json={"message": message},
        )
        self._raise_for_status(resp)
        if not resp.content:
            return None
        try:
            data = resp.json()
        except ValueError:
            return None
        if data is None:
            return None
        if isinstance(data, dict):
            return data
        return {"detail": str(data)}

    @staticmethod
    def _raise_for_status(resp: httpx.Response) -> None:
        if resp.status_code >= 400:
            raise DevinAPIError(resp.status_code, resp.text)
