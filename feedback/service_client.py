"""Reads and deletes anonymous messages. The secret token comes from the credential store."""

from __future__ import annotations

import json
import re
from typing import Any

import httpx
import keyring
from keyring.errors import KeyringError

from feedback.rules import ROOT

SETTINGS = ROOT / "feedback" / "service" / "service.json"
STORE = "part-whisper-feedback"
TOKEN_NAME = "read-token"  # noqa: S105
MESSAGE_ID = re.compile(r"[0-9a-f]{8}-(?:[0-9a-f]{4}-){3}[0-9a-f]{12}")


class ServiceError(RuntimeError):
    """A call did not work. The message never holds the token."""


def stored_token() -> str | None:
    try:
        return keyring.get_password(STORE, TOKEN_NAME)
    except (KeyringError, OSError, ValueError):
        return None


def hostname() -> str | None:
    """None until the service is live."""
    return json.loads(SETTINGS.read_text(encoding="utf-8"))["hostname"] or None


def connect() -> Service | None:
    """None when there is no service yet. A missing token is an error, not "no messages"."""
    host = hostname()
    if not host:
        return None
    token = stored_token()
    if not token:
        raise ServiceError("The token of the feedback service is not in the credential store.")
    return Service(host, token)


class Service:
    def __init__(self, host: str, token: str, transport: httpx.BaseTransport | None = None) -> None:
        self._client = httpx.Client(
            base_url=f"https://{host}/api/",
            headers={"Authorization": f"Bearer {token}"},
            timeout=30,
            transport=transport,
        )

    def __repr__(self) -> str:
        return "Service()"

    def call(self, method: str, path: str) -> Any:
        try:
            response = self._client.request(method, path)
        except (httpx.HTTPError, httpx.InvalidURL, ValueError):
            raise ServiceError("The feedback service can't be reached.") from None
        if response.status_code != 200:
            raise ServiceError(f"The feedback service answered with status {response.status_code}.")
        try:
            return response.json()
        except ValueError:
            raise ServiceError("The feedback service sent no JSON.") from None

    def messages(self) -> list[dict[str, str]]:
        """Messages that no round has dealt with, oldest first."""
        answer = self.call("GET", "messages")
        found = answer.get("messages") if isinstance(answer, dict) else None
        if not isinstance(found, list) or not all(
            isinstance(one, dict)
            and MESSAGE_ID.fullmatch(str(one.get("id")))
            and all(isinstance(one.get(name), str) for name in ("type", "message", "version"))
            for one in found
        ):
            raise ServiceError("The feedback service sent an unknown format.")
        return found

    def mark_handled(self, message_id: str) -> None:
        self.call("POST", f"messages/{message_id}/handled")

    def delete(self, message_id: str) -> None:
        self.call("DELETE", f"messages/{message_id}")
