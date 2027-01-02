"""Saved parts: files next to the settings, hostile ids, damaged files and two writers."""

from __future__ import annotations

import base64
import json
import os
import subprocess
import sys
import time
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient

from part_whisper.recipe.schema import Recipe
from part_whisper.server import parts as server_parts
from part_whisper.server.app import create_app
from part_whisper.server.models import SavePartRequest
from part_whisper.server.parts import PartsError, PartStore
from part_whisper.server.store import SettingsStore, load_examples

PNG = base64.b64encode(b"\x89PNG\r\n\x1a\n" + b"0" * 20).decode()
OTHER_ID = "0123456789abcdef0123456789abcdef"


def started(folder: Path) -> TestClient:
    """The program after a start. Saved parts need neither the CAD workers nor an AI."""
    app = create_app(None, SettingsStore(folder), web_files=None)
    return TestClient(app, base_url="http://127.0.0.1:8765", raise_server_exceptions=False)


@pytest.fixture
def client(tmp_path: Path) -> TestClient:
    return started(tmp_path)


def wish(example: str = "wall_bracket", **change: Any) -> dict[str, Any]:
    recipe = load_examples()[example].recipe.model_dump(mode="json")
    name = change.pop("name", None)
    if name:
        recipe["name"] = name
    return {"recipe": recipe, "size_mm": [60, 50, 60], "picture": PNG, **change}


def save(client: TestClient, **change: Any) -> dict[str, Any]:
    answer = client.post("/api/parts", json=wish(**change))
    assert answer.status_code == 200, answer.text
    return answer.json()


def names(client: TestClient) -> list[str]:
    return [part["name"] for part in client.get("/api/parts").json()["parts"]]


def files(folder: Path) -> list[Path]:
    return sorted((folder / "parts").glob("*.json"))


def test_a_part_is_still_there_after_a_restart(client: TestClient, tmp_path: Path) -> None:
    assert client.get("/api/parts").json() == {"parts": [], "problems": [], "limit": 200}
    assert not (tmp_path / "parts").exists()
    saved = save(client, name="Shelf for the hall")

    again = started(tmp_path)
    listed = again.get("/api/parts").json()["parts"]
    assert listed == [saved]
    assert saved["name"] == "Shelf for the hall"
    assert saved["size_mm"] == [60, 50, 60]
    assert saved["version"] == 1
    opened = again.get(f"/api/parts/{saved['id']}").json()
    assert opened == {"info": saved, "recipe": wish(name="Shelf for the hall")["recipe"]}
    picture = again.get(f"/api/parts/{saved['id']}/picture")
    assert picture.headers["content-type"] == "image/png"
    assert picture.content == base64.b64decode(PNG)


def test_the_newest_part_comes_first(client: TestClient) -> None:
    first = save(client, name="One")
    save(client, name="Two")
    assert names(client) == ["Two", "One"]
    client.put(f"/api/parts/{first['id']}", json=wish(name="One, wider", version=1))
    assert names(client) == ["One, wider", "Two"]


def test_no_measured_result_is_stored(client: TestClient, tmp_path: Path) -> None:
    save(client)
    (file,) = files(tmp_path)
    stored = json.loads(file.read_text(encoding="utf-8"))
    assert set(stored) == {"format", "saved_at", "version", "size_mm", "picture", "recipe"}


def test_a_part_that_was_saved_elsewhere_is_not_replaced_by_accident(client: TestClient) -> None:
    part = save(client, name="Hook")
    address = f"/api/parts/{part['id']}"
    assert client.put(address, json=wish(name="From window 1", version=1)).json()["version"] == 2
    late = client.put(address, json=wish(name="From window 2", version=1))
    assert late.status_code == 409
    assert late.json()["code"] == "changed"
    assert names(client) == ["From window 1"]
    # The user was asked and wants it.
    assert client.put(address, json=wish(name="From window 2")).json()["version"] == 3
    assert names(client) == ["From window 2"]


def test_a_deleted_part_can_come_back_for_an_hour(client: TestClient, tmp_path: Path) -> None:
    part = save(client)
    address = f"/api/parts/{part['id']}"
    assert client.delete(address).status_code == 204
    assert names(client) == []
    for answer in (client.get(address), client.delete(address), client.put(address, json=wish())):
        assert answer.status_code == 404
        assert answer.json()["message"] == "This saved part does not exist any more."
    assert client.post(f"{address}/restore", json={}).json() == part
    assert names(client) == [part["name"]]
    # Twice does no harm.
    assert client.post(f"{address}/restore", json={}).json() == part

    client.delete(address)
    (deleted,) = (tmp_path / "parts").glob("*.deleted")
    old = time.time() - server_parts.DELETED_KEPT - 60
    os.utime(deleted, (old, old))
    assert names(client) == []
    assert not deleted.exists()
    assert client.post(f"{address}/restore", json={}).status_code == 404


def test_the_hour_starts_with_deleting_and_not_with_saving(
    client: TestClient, tmp_path: Path
) -> None:
    part = save(client)
    old = time.time() - 90 * 24 * 3600
    os.utime(files(tmp_path)[0], (old, old))
    client.delete(f"/api/parts/{part['id']}")
    assert names(client) == []
    assert client.post(f"/api/parts/{part['id']}/restore", json={}).status_code == 200


@pytest.mark.parametrize(
    "part_id",
    [
        "..%2F..%2Fsettings",
        "..%5C..%5Csettings",
        "%2E%2E",
        "settings",
        "lock",
        "C:settings",
        OTHER_ID.upper(),
        OTHER_ID + "%0A",
        OTHER_ID + "%00",
        OTHER_ID + ".json",
        OTHER_ID[:-1] + "%D9%A1",
        "a" * 5000,
    ],
)
def test_no_file_outside_can_be_reached(client: TestClient, tmp_path: Path, part_id: str) -> None:
    save(client)
    client.put("/api/settings", json={"provider": "none"})
    (tmp_path / f"{OTHER_ID}.json").write_text("{}", encoding="utf-8")
    before = {path: path.read_bytes() for path in tmp_path.rglob("*") if path.is_file()}
    address = f"/api/parts/{part_id}"
    for answer in (
        client.get(address),
        client.get(f"{address}/picture"),
        client.put(address, json=wish()),
        client.delete(address),
        client.post(f"{address}/restore", json={}),
    ):
        assert answer.status_code in {404, 405}
    assert {path: path.read_bytes() for path in tmp_path.rglob("*") if path.is_file()} == before


def test_damaged_files_are_named_and_stay(client: TestClient, tmp_path: Path) -> None:
    save(client, name="Good")
    good = json.loads(files(tmp_path)[0].read_text(encoding="utf-8"))
    evil = {**good, "recipe": {**good["recipe"], "code": "import os"}}
    broken = {
        "1": (b"", "damaged"),
        "2": (b'{"format": 1, "saved_at"', "damaged"),
        "3": (b"\xff\xfe\x00", "damaged"),
        "4": (b"[" * 100_000, "damaged"),
        "5": (json.dumps(evil).encode(), "damaged"),
        "6": (b" " * (server_parts.MAX_FILE + 1), "too large"),
        "7": (json.dumps({**good, "format": 2, "new": 1}).encode(), "newer version"),
        "8": (
            json.dumps({**good, "recipe": {**good["recipe"], "schema_version": 2}}).encode(),
            "newer version",
        ),
        "9": (b'{"format": 1e999, "version": NaN}', "damaged"),
    }
    written = {}
    for digit, (data, _) in broken.items():
        path = tmp_path / "parts" / f"{digit * 32}.json"
        path.write_bytes(data)
        written[path] = data
    (tmp_path / "parts" / f"{'a' * 32}.json").mkdir()
    (tmp_path / "parts" / "my notes.json").write_text("mine", encoding="utf-8")

    answer = client.get("/api/parts").json()
    assert [part["name"] for part in answer["parts"]] == ["Good"]
    assert len(answer["problems"]) == len(broken) + 1
    for digit, (_, word) in broken.items():
        (problem,) = [text for text in answer["problems"] if digit * 32 in text]
        assert word in problem
        address = f"/api/parts/{digit * 32}"
        for refused in (client.get(address), client.put(address, json=wish())):
            assert refused.status_code == 400
            assert refused.json() == {"message": problem, "code": "unreadable"}
    assert all(path.read_bytes() == data for path, data in written.items())
    assert str(tmp_path) not in json.dumps(answer)


def test_only_real_pictures_are_kept(client: TestClient, tmp_path: Path) -> None:
    fake = base64.b64encode(b"<svg onload=alert(1)>").decode()
    for bad in (fake, "not base64!", None):
        part = save(client, picture=bad)
        assert part["has_picture"] is False
        assert client.get(f"/api/parts/{part['id']}/picture").status_code == 404
    # A file that was changed by hand is checked as well.
    for file in files(tmp_path):
        file.write_text(
            json.dumps({**json.loads(file.read_text(encoding="utf-8")), "picture": fake}),
            encoding="utf-8",
        )
    listed = client.get("/api/parts").json()
    assert listed["problems"] == []
    assert [part["has_picture"] for part in listed["parts"]] == [False] * 3


def test_limits_are_explained(client: TestClient, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(server_parts, "MAX_PARTS", 2)
    first, _ = save(client), save(client)
    full = client.post("/api/parts", json=wish())
    assert full.status_code == 400
    assert full.json()["code"] == "library_full"
    assert "Delete one" in full.json()["message"]
    # What is there can still be saved again, and deleting makes room.
    assert client.put(f"/api/parts/{first['id']}", json=wish(version=1)).status_code == 200
    client.delete(f"/api/parts/{first['id']}")
    save(client)
    assert client.post(f"/api/parts/{first['id']}/restore", json={}).json()["code"] == (
        "library_full"
    )

    assert client.post("/api/parts", json=wish(picture="A" * 400_001)).status_code == 400
    monkeypatch.setattr(server_parts, "MAX_FILE", 1000)
    large = client.put(f"/api/parts/{OTHER_ID}", json=wish())
    assert large.status_code == 404
    monkeypatch.setattr(server_parts, "MAX_PARTS", 9)
    assert client.post("/api/parts", json=wish()).json()["code"] == "too_large"


def test_a_wrong_recipe_is_never_saved(client: TestClient, tmp_path: Path) -> None:
    body = wish()
    body["recipe"]["features"][0]["run"] = "print(1)"
    assert client.post("/api/parts", json=body).json()["code"] == "invalid"
    assert client.post("/api/parts", json=wish(size_mm=[1, 2])).json()["code"] == "invalid"
    assert client.post("/api/parts", json=wish(path="../x")).json()["code"] == "invalid"
    assert not (tmp_path / "parts").exists()


def test_other_websites_can_not_touch_saved_parts(client: TestClient) -> None:
    part = save(client)
    evil = {"origin": "https://evil.example"}
    address = f"/api/parts/{part['id']}"
    assert client.delete(address, headers=evil).status_code == 403
    picture = client.get(f"{address}/picture", headers={"sec-fetch-site": "cross-site"})
    assert picture.status_code == 403
    assert client.post("/api/parts", content="{}").status_code == 415
    assert names(client) == [part["name"]]


def test_a_crash_while_writing_keeps_the_part_from_before(
    client: TestClient, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    part = save(client, name="Before")

    def crash(source: Path, target: Path) -> None:
        raise OSError("disk is full")

    with monkeypatch.context() as patched:
        patched.setattr(server_parts, "_replace", crash)
        answer = client.put(f"/api/parts/{part['id']}", json=wish(name="After"))
        assert answer.status_code == 500
        assert answer.json()["code"] == "no_folder"
        assert "disk is full" not in answer.text
    assert names(client) == ["Before"]
    assert list((tmp_path / "parts").glob("*.tmp")) == []


def test_half_files_of_a_crash_are_removed_later(client: TestClient, tmp_path: Path) -> None:
    save(client)
    half = tmp_path / "parts" / "part-abc.tmp"
    half.write_text("{", encoding="utf-8")
    names(client)
    assert half.exists(), "it could belong to a program that is writing right now"
    os.utime(half, (1, 1))
    names(client)
    assert not half.exists()


WRITER = """
import sys
from pathlib import Path
from part_whisper.server.models import SavePartRequest
from part_whisper.server.parts import PartStore
from part_whisper.server.store import load_examples
store = PartStore(Path(sys.argv[1]))
wish = SavePartRequest(recipe=load_examples()["hook"].recipe)
for _ in range(20):
    store.update(sys.argv[2], wish)
    store.add(wish)
    assert store.all().problems == []
"""


def test_two_programs_that_save_at_the_same_time_lose_nothing(tmp_path: Path) -> None:
    store = PartStore(tmp_path)
    recipe = Recipe.model_validate(wish()["recipe"])
    shared = store.add(SavePartRequest(recipe=recipe))
    command = [sys.executable, "-c", WRITER, str(tmp_path), shared.id]
    writers = [subprocess.Popen(command, stderr=subprocess.PIPE) for _ in range(2)]
    for writer in writers:
        _, errors = writer.communicate(timeout=60)
        assert writer.returncode == 0, errors.decode()
    saved = store.all()
    assert saved.problems == []
    assert len(saved.parts) == 41
    assert store.get(shared.id).info.version == 41


def test_a_lock_that_stays_is_explained(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    store, other = PartStore(tmp_path), PartStore(tmp_path)
    monkeypatch.setattr(server_parts, "LOCK_WAIT", 0.05)
    with store._locked(), pytest.raises(PartsError, match="are in use"):
        other.add(SavePartRequest(recipe=Recipe.model_validate(wish()["recipe"])))


def test_a_folder_that_can_not_be_read_is_named(client: TestClient, tmp_path: Path) -> None:
    (tmp_path / "parts").write_text("not a folder", encoding="utf-8")
    listed = client.get("/api/parts").json()
    assert (listed["parts"], len(listed["problems"])) == ([], 1)
    assert (tmp_path / "parts").read_text(encoding="utf-8") == "not a folder"
