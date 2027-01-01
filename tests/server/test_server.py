"""The server with a stand-in for the CAD workers and the AI."""

from __future__ import annotations

import asyncio
import base64
import threading
import time
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import httpx
import pytest
import uvicorn
from fastapi.testclient import TestClient

from part_whisper.ai.keys import KeyStoreError
from part_whisper.ai.layout import lay_out
from part_whisper.contracts import (
    BuildResult,
    ChatResult,
    ChecksResult,
    LighterResult,
    PrintResult,
    Problem,
    RequirementRow,
    StressResult,
    recipe_hash,
)
from part_whisper.recipe.schema import Recipe
from part_whisper.server import jobs as server_jobs
from part_whisper.server.app import create_app
from part_whisper.server.models import ProviderStatus
from part_whisper.server.report import make_report
from part_whisper.server.store import SettingsStore, load_examples
from part_whisper.worker import WorkerError

KEY = "test-key-that-must-stay-private"
PNG = base64.b64encode(b"\x89PNG\r\n\x1a\n" + b"0" * 20).decode()


class StandIn:
    def __init__(self) -> None:
        self.ready = True
        self.keys: dict[str, str] = {}
        self.check_calls = 0
        self.check_seconds = 0.0
        self.fail = False
        self.worker_error: str | None = None
        self.printing: PrintResult | None = None
        self.lighter_seconds = 0.0

    async def start(self) -> None: ...
    async def stop(self) -> None: ...

    async def build(self, recipe: Recipe) -> BuildResult:
        row = RequirementRow(id="a", asked="<b>two</b> holes", got="2 holes", status="met")
        return BuildResult(recipe_hash=recipe_hash(recipe), ok=True, rows=[row], weight_g=42.4)

    async def export(self, recipe: Recipe, kind: str, printing: PrintResult | None = None) -> bytes:
        self.maybe_fail()
        self.printing = printing
        return f"{kind} of {recipe.name}".encode()

    def maybe_fail(self) -> None:
        if self.worker_error:
            raise WorkerError(Problem(level="error", code="too_slow", message=self.worker_error))

    async def checks(self, recipe: Recipe, settings: Any, progress: Any) -> ChecksResult:
        self.maybe_fail()
        self.check_calls += 1
        progress(0.5, "Half way")
        await asyncio.sleep(self.check_seconds)
        if self.fail:
            raise RuntimeError("secret detail")
        mark = recipe_hash(recipe)
        return ChecksResult(
            recipe_hash=mark,
            stress=StressResult(
                recipe_hash=mark,
                verdict="looks_ok",
                headline="Looks OK",
                material="PLA",
                safety_factor=2.97,
                required_factor=3,
                not_checked=["Wall screws"],
            ),
            printing=PrintResult(recipe_hash=mark, status="ok", headline="No supports needed"),
        )

    async def lighter(self, recipe: Recipe, settings: Any, progress: Any) -> LighterResult:
        await asyncio.sleep(self.lighter_seconds)
        return LighterResult(found=False, before_g=1, tried=3, passed=0, explanation="Nothing.")

    async def chat(self, request: Any, settings: Any) -> ChatResult:
        return ChatResult(kind="not_understood", message="What do you mean?")

    async def provider_status(self, settings: Any) -> ProviderStatus:
        return ProviderStatus(provider="none", reachable=False, message="No AI chosen.")

    def save_key(self, provider: str, key: str, address: str) -> None:
        if " " in key:
            raise KeyStoreError("This does not look like a key.")
        self.keys[provider] = key

    def delete_key(self, provider: str) -> None:
        self.keys.pop(provider, None)

    def has_key(self, provider: str, address: str) -> bool:
        return provider in self.keys and address != "https://new.example.com/v1"

    def key_address(self) -> str | None:
        return "https://old.example.com:443" if "openai_compatible" in self.keys else None


@pytest.fixture
def backend() -> StandIn:
    return StandIn()


@pytest.fixture
def client(backend: StandIn, tmp_path: Path) -> Iterator[TestClient]:
    app = create_app(backend, SettingsStore(tmp_path), web_files=None)
    with TestClient(app, base_url="http://127.0.0.1:8765", raise_server_exceptions=False) as client:
        yield client


@pytest.fixture
def body() -> dict[str, Any]:
    return {"recipe": load_examples()["wall_bracket"].recipe.model_dump(mode="json")}


def wait(client: TestClient, job: dict[str, Any], *states: str) -> dict[str, Any]:
    for _ in range(200):
        job = client.get(f"/api/jobs/{job['id']}").json()
        if job["state"] in states:
            return job
        time.sleep(0.01)
    raise AssertionError(f"job stayed {job['state']}")


def test_examples_start_with_the_bracket(client: TestClient) -> None:
    infos = client.get("/api/examples").json()
    assert infos[0]["id"] == "wall_bracket"
    assert client.get("/api/examples/flange").json()["recipe"]["name"] == "Flange"
    missing = client.get("/api/examples/..%2Fsecret")
    assert missing.status_code == 404
    assert missing.json()["code"] == "not_found"


def test_build_returns_the_hash_of_the_recipe(client: TestClient, body: dict[str, Any]) -> None:
    answer = client.post("/api/build", json=body).json()
    assert answer["recipe_hash"] == recipe_hash(Recipe.model_validate(body["recipe"]))


def test_not_ready_is_said_plainly(
    client: TestClient, backend: StandIn, body: dict[str, Any]
) -> None:
    backend.ready = False
    answer = client.post("/api/build", json=body)
    assert answer.status_code == 503
    assert "starting" in answer.json()["message"]


def test_checks_are_remembered_until_something_changes(
    client: TestClient, backend: StandIn, body: dict[str, Any]
) -> None:
    job = wait(client, client.post("/api/checks", json=body).json(), "done")
    assert job["checks"]["stress"]["headline"] == "Looks OK"
    assert client.post("/api/checks", json=body).json()["state"] == "done"
    assert backend.check_calls == 1

    settings = client.get("/api/settings").json()
    settings.pop("has_key")
    settings.pop("other_key_address")
    settings["checks"]["safety_factor_plastic"] = 4
    client.put("/api/settings", json=settings)
    wait(client, client.post("/api/checks", json=body).json(), "done")
    body["recipe"]["parameters"][0]["value"] = 70
    wait(client, client.post("/api/checks", json=body).json(), "done")
    assert backend.check_calls == 3


def test_a_new_check_stops_the_one_before(
    client: TestClient, backend: StandIn, body: dict[str, Any]
) -> None:
    backend.check_seconds = 30
    first = client.post("/api/checks", json=body).json()
    wait(client, first, "running")
    backend.check_seconds = 0
    body["recipe"]["parameters"][0]["value"] = 70
    second = client.post("/api/checks", json=body).json()
    assert wait(client, first, "cancelled")["checks"] is None
    assert wait(client, second, "done")["checks"]["recipe_hash"] == second["recipe_hash"]


def test_cancel_and_failure(client: TestClient, backend: StandIn, body: dict[str, Any]) -> None:
    backend.check_seconds = 30
    job = client.post("/api/checks", json=body).json()
    assert client.delete(f"/api/jobs/{job['id']}").json()["state"] == "cancelled"
    backend.check_seconds, backend.fail = 0, True
    failed = wait(client, client.post("/api/checks", json=body).json(), "failed")
    assert "secret detail" not in failed["message"]


def test_worker_errors_reach_the_user(
    client: TestClient, backend: StandIn, body: dict[str, Any]
) -> None:
    backend.worker_error = "This part took too long."
    answer = client.post("/api/export/step", json=body)
    assert answer.status_code == 400
    assert answer.json() == {"message": "This part took too long.", "code": "too_slow"}
    job = wait(client, client.post("/api/checks", json=body).json(), "failed")
    assert job["message"] == "This part took too long."


def test_a_changed_part_stops_the_search_for_a_lighter_one(
    client: TestClient, backend: StandIn, body: dict[str, Any]
) -> None:
    backend.lighter_seconds = 30
    search = client.post("/api/lighter", json=body).json()
    wait(client, search, "running")
    wait(client, client.post("/api/checks", json=body).json(), "done")
    assert client.get(f"/api/jobs/{search['id']}").json()["state"] == "running"
    body["recipe"]["parameters"][0]["value"] = 70
    client.post("/api/checks", json=body)
    wait(client, search, "cancelled")


@pytest.mark.parametrize(
    ("kind", "name"),
    [
        ("step", "wall-bracket.step"),
        ("stl", "wall-bracket.stl"),
        ("3mf", "wall-bracket.3mf"),
        ("pdf", "wall-bracket.pdf"),
        ("script", "wall-bracket.py"),
    ],
)
def test_export_names(client: TestClient, body: dict[str, Any], kind: str, name: str) -> None:
    body["recipe"]["name"] = 'Wall "bracket"\r\nX-Bad: 1'
    answer = client.post(f"/api/export/{kind}", json=body)
    assert answer.status_code == 200
    assert "x-bad" not in answer.headers
    body["recipe"]["name"] = "Wall bracket"
    header = client.post(f"/api/export/{kind}", json=body).headers["content-disposition"]
    assert header == f'attachment; filename="{name}"'


def test_a_3mf_file_gets_the_print_check_of_exactly_this_part(
    client: TestClient, backend: StandIn, body: dict[str, Any]
) -> None:
    """Known checks are used. Unknown ones are made first, so that no direction is guessed."""
    client.post("/api/export/stl", json=body)
    assert (backend.check_calls, backend.printing) == (0, None)
    for width, calls in [(60, 1), (60, 1), (70, 2)]:
        body["recipe"]["parameters"][0]["value"] = width
        answer = client.post("/api/export/3mf", json=body)
        assert answer.headers["content-type"] == "model/3mf"
        assert answer.headers["content-disposition"].endswith('.3mf"')
        assert backend.check_calls == calls
        assert backend.printing is not None
        assert backend.printing.recipe_hash == recipe_hash(Recipe.model_validate(body["recipe"]))
    assert client.post("/api/checks", json=body).json()["state"] == "done"
    assert backend.check_calls == 2


def test_keys_are_never_sent_back(client: TestClient, backend: StandIn) -> None:
    assert client.put("/api/keys/anthropic", json={"key": KEY}).status_code == 204
    assert backend.keys == {"anthropic": KEY}
    settings = client.get("/api/settings")
    assert KEY not in settings.text
    assert settings.json()["has_key"] == {"anthropic": True, "openai_compatible": False}
    assert client.delete("/api/keys/anthropic").status_code == 204
    assert client.get("/api/settings").json()["has_key"]["anthropic"] is False


def test_a_key_for_an_earlier_address_is_shown_so_that_it_can_be_removed(
    client: TestClient,
) -> None:
    client.put("/api/keys/openai_compatible", json={"key": KEY, "address": "https://old"})
    settings = client.get("/api/settings").json()
    assert settings["other_key_address"] is None
    del settings["has_key"], settings["other_key_address"]
    settings |= {"provider": "openai_compatible", "base_url": "https://new.example.com/v1"}
    now = client.put("/api/settings", json=settings).json()
    assert now["has_key"]["openai_compatible"] is False
    assert now["other_key_address"] == "https://old.example.com:443"
    client.delete("/api/keys/openai_compatible")
    assert client.get("/api/settings").json()["other_key_address"] is None


def test_a_key_that_cannot_be_stored_is_explained(client: TestClient) -> None:
    answer = client.put("/api/keys/anthropic", json={"key": "two words of text"})
    assert answer.status_code == 400
    assert answer.json() == {"message": "This does not look like a key.", "code": "key_not_stored"}


def test_an_example_brings_its_recorded_chat(client: TestClient) -> None:
    steps = client.get("/api/examples/wall_bracket").json()["recorded_chat"]
    assert [step["action"] for step in steps] == ["none", "make_lighter", "none"]
    listed = {e["id"]: e["has_recorded_chat"] for e in client.get("/api/examples").json()}
    assert listed["wall_bracket"]
    assert not listed["flange"]


def test_an_error_never_repeats_a_key(client: TestClient) -> None:
    answer = client.put("/api/keys/anthropic", json={"key": KEY, "extra": KEY})
    assert answer.status_code == 400
    assert KEY not in answer.text


def test_a_request_without_a_length_is_refused(client: TestClient) -> None:
    def pieces() -> Iterator[bytes]:
        yield b'{"recipe": '
        yield b"1}"

    headers = {"content-type": "application/json"}
    answer = client.post("/api/build", content=pieces(), headers=headers)
    assert answer.status_code == 413


@pytest.mark.parametrize("bed", ["1e999", "-5", "NaN", "0"])
def test_a_printer_without_a_real_size_is_refused(client: TestClient, bed: str) -> None:
    before = client.get("/api/settings").json()
    text = '{"checks": {"printer": {"bed_mm": [220, 220, SIZE]}}}'.replace("SIZE", bed)
    headers = {"content-type": "application/json"}
    assert client.put("/api/settings", content=text, headers=headers).status_code == 400
    assert client.get("/api/settings").json() == before


def test_forms_from_other_pages_are_refused(client: TestClient) -> None:
    answer = client.post("/api/build", content="a=1", headers={"content-type": "text/plain"})
    assert answer.status_code == 415


def test_report_escapes_texts_and_checks_pictures(client: TestClient, body: dict[str, Any]) -> None:
    wait(client, client.post("/api/checks", json=body).json(), "done")
    evil = '<script>alert(1)</script>"'
    body["recipe"]["assumptions"] = [evil]
    body["pictures"] = [
        {"title": "Front", "png": PNG},
        {"title": evil, "png": base64.b64encode(b"<svg onload=alert(1)>").decode()},
    ]
    html = client.post("/api/report", json=body).text
    assert "<script" not in html
    assert "<b>two" not in html
    assert html.count("<img") == 1
    assert "Looks OK" in html
    assert "Safety factor 2.9, wanted at least 3." in html
    assert "Wall screws" in html
    assert "can't prove" in html


@pytest.mark.parametrize(
    "promise",
    [
        "A wall bracket. It is certified and safely holds 500 kg.",
        "Tested for 500 kg.",
        "Rated for 500 kg. Approved for climbing.",
    ],
)
def test_a_report_repeats_no_promise_from_a_file(
    client: TestClient, body: dict[str, Any], promise: str
) -> None:
    body["recipe"]["summary"] = promise
    page = client.post("/api/report", json=body).text
    assert f"<p>{body['recipe']['name']}, " in page
    assert "500 kg" not in page
    assert "climbing" not in page


def test_a_report_names_every_print_problem(client: TestClient, body: dict[str, Any]) -> None:
    thin = "One wall is only 0.6 mm thick."
    printing = PrintResult(
        recipe_hash="",
        status="warning",
        headline="Needs supports",
        reason="An edge hangs in the air.",
        problems=[Problem(level="warning", code="thin_wall", message=thin)],
    )
    stress = StressResult(
        recipe_hash="", verdict="could_not_check", headline="Could not check", material="PLA"
    )
    checks = ChecksResult(recipe_hash="", stress=stress, printing=printing)
    built = BuildResult.model_validate(client.post("/api/build", json=body).json())
    page = make_report(Recipe.model_validate(body["recipe"]), built, checks, [])
    assert "An edge hangs in the air." in page
    assert page.count(thin) == 1


def test_a_report_describes_the_part_with_its_newest_sizes(
    client: TestClient, body: dict[str, Any]
) -> None:
    name = body["recipe"]["name"]
    body["recipe"]["summary"] = f"{name}, 1 x 2 x 3 mm, with 9 holes for M8 screws."
    page = client.post("/api/report", json={**body, "pictures": []}).text
    width, depth, height = lay_out(Recipe.model_validate(body["recipe"])).size
    assert f"{name}, {width:g} x {depth:g} x {height:g} mm" in page
    assert "1 x 2 x 3 mm" not in page
    assert "9 holes" not in page


def test_texts_come_in_the_language_of_the_browser(client: TestClient) -> None:
    texts = ["Looks OK", "Wall thickness", "Omas Regal", ""]
    answer = client.post("/api/texts", json={"language": "de", "texts": texts})
    assert answer.json() == {"texts": ["Sieht gut aus", "Wandstärke", "Omas Regal", ""]}
    assert client.post("/api/texts", json={"language": "en", "texts": texts}).json() == {
        "texts": texts
    }
    for wrong in ({"language": "fr", "texts": []}, {"language": "de", "texts": ["a"] * 2001}):
        assert client.post("/api/texts", json=wrong).status_code == 400


def test_the_language_is_kept(client: TestClient) -> None:
    settings = client.get("/api/settings").json()
    assert settings["language"] is None
    del settings["has_key"], settings["other_key_address"]
    client.put("/api/settings", json=settings | {"language": "he"})
    assert client.get("/api/settings").json()["language"] == "he"
    assert client.put("/api/settings", json=settings | {"language": "fr"}).status_code == 400


@pytest.mark.parametrize(
    ("language", "direction", "careful", "sign"),
    [
        ("de", "ltr", "nicht beweisen", "Sieht gut aus"),
        ("he", "rtl", "הערכה גסה", "נראה בסדר"),
    ],
)
def test_a_report_in_another_language(
    client: TestClient, body: dict[str, Any], language: str, direction: str, careful: str, sign: str
) -> None:
    wait(client, client.post("/api/checks", json=body).json(), "done")
    body["recipe"]["assumptions"] = ["<b>Something only an AI says"]
    page = client.post("/api/report", json={**body, "language": language}).text
    assert f'<html lang="{language}" dir="{direction}">' in page
    assert careful in page
    assert sign in page
    assert "Checks" not in page
    assert "<b>Something" not in page
    assert ("<bdi>&lt;b&gt;Something" in page) == (direction == "rtl")


def test_a_report_without_checks_shows_what_is_missing(
    client: TestClient, body: dict[str, Any]
) -> None:
    html = client.post("/api/report", json=body).text
    assert html.count("The checks were not finished when this report was made") == 2
    assert "Not checked yet" in html
    body["recipe"]["display_unit"] = "in"
    html = client.post("/api/report", json=body).text
    sizes = html.split("<h2>Dimensions</h2>")[1]
    assert " in</td>" in sizes
    assert " mm</td>" not in sizes


def test_two_tabs_do_not_stop_each_other(
    client: TestClient, backend: StandIn, body: dict[str, Any]
) -> None:
    backend.check_seconds = backend.lighter_seconds = 30
    one, two = {"x-tab": "one"}, {"x-tab": "two"}
    search = client.post("/api/lighter", json=body, headers=one).json()
    check = client.post("/api/checks", json=body, headers=one).json()
    body["recipe"]["parameters"][0]["value"] = 70
    other = client.post("/api/checks", json=body, headers=two).json()
    client.post("/api/lighter", json=body, headers=two)
    for job in (search, check, other):
        wait(client, job, "running")
    client.post("/api/checks", json=body, headers=one)
    wait(client, search, "cancelled")
    wait(client, check, "cancelled")
    wait(client, other, "running")


def test_work_of_a_closed_tab_ends(
    client: TestClient, backend: StandIn, body: dict[str, Any], monkeypatch: pytest.MonkeyPatch
) -> None:
    backend.check_seconds = 30
    first = client.post("/api/checks", json=body, headers={"x-tab": "one"}).json()
    wait(client, first, "running")
    monkeypatch.setattr(server_jobs, "FORGOTTEN", -1.0)
    client.post("/api/checks", json=body, headers={"x-tab": "two"})
    wait(client, first, "cancelled")


def test_the_ai_stops_when_the_browser_stops_waiting(backend: StandIn, tmp_path: Path) -> None:
    ended = threading.Event()

    async def slow_chat(request: Any, settings: Any) -> ChatResult:
        try:
            await asyncio.sleep(30)
        except asyncio.CancelledError:
            ended.set()
            raise
        raise AssertionError("nobody stopped it")

    backend.chat = slow_chat  # type: ignore[method-assign]
    app = create_app(backend, SettingsStore(tmp_path), web_files=None)
    server = uvicorn.Server(uvicorn.Config(app, host="127.0.0.1", port=0, log_level="error"))
    thread = threading.Thread(target=server.run, daemon=True)
    thread.start()
    try:
        while not server.started:
            time.sleep(0.02)
        port = server.servers[0].sockets[0].getsockname()[1]
        address = f"http://127.0.0.1:{port}/api/chat"
        with pytest.raises(httpx.ReadTimeout):
            httpx.post(address, json={"message": "a plate"}, timeout=1)
        assert ended.wait(5)
    finally:
        server.should_exit = True
        thread.join(10)


def test_settings_survive_a_restart_and_a_broken_file(tmp_path: Path) -> None:
    store = SettingsStore(tmp_path)
    changed = store.load().model_copy(update={"provider": "ollama", "model": "some-model"})
    store.save(changed)
    assert SettingsStore(tmp_path).load() == changed
    store.path.write_text("{broken", encoding="utf-8")
    assert SettingsStore(tmp_path).load().provider == "none"
    assert list(tmp_path.glob("*.tmp")) == []
