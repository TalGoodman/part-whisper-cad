"""Other websites and other computers must not reach the local server."""

import pytest
from fastapi.testclient import TestClient

from part_whisper.server.app import create_app

OK = {"host": "127.0.0.1:8765"}


@pytest.fixture(scope="module")
def client() -> TestClient:
    return TestClient(create_app())


@pytest.mark.parametrize(
    "headers",
    [
        OK,
        {"host": "localhost:8765"},
        OK | {"origin": "http://127.0.0.1:8765", "sec-fetch-site": "same-origin"},
        OK | {"sec-fetch-site": "none"},
    ],
)
def test_own_page_is_allowed(client: TestClient, headers: dict[str, str]) -> None:
    assert client.get("/api/health", headers=headers).status_code == 200


@pytest.mark.parametrize(
    "headers",
    [
        {"host": "evil.example"},
        {"host": "127.0.0.1.evil.example:8765"},
        {"host": "192.168.1.20:8765"},
        {"host": ""},
        OK | {"origin": "https://evil.example"},
        OK | {"origin": "null"},
        OK | {"origin": "http://127.0.0.1:9999"},
        OK | {"sec-fetch-site": "cross-site"},
        OK | {"sec-fetch-site": "same-site"},
    ],
)
def test_others_are_refused(client: TestClient, headers: dict[str, str]) -> None:
    assert client.get("/api/health", headers=headers).status_code == 403
