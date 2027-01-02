"""One check for everybody who waits for the same part."""

from __future__ import annotations

import asyncio
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import Any

import httpx
import pytest
import uvicorn
from fastapi.testclient import TestClient

from part_whisper.contracts import ChecksResult
from part_whisper.recipe.schema import Recipe
from part_whisper.server import app as server_app
from part_whisper.server.app import create_app
from part_whisper.server.shared import SharedChecks
from part_whisper.server.store import SettingsStore, load_examples
from tests.server.test_server import StandIn, wait

BODY = {"recipe": load_examples()["wall_bracket"].recipe.model_dump(mode="json")}


class Counting(StandIn):
    """Checks that wait until they are let go. It counts those that were stopped."""

    def __init__(self) -> None:
        super().__init__()
        self.go = threading.Event()
        self.stopped = 0

    async def checks(self, recipe: Recipe, settings: Any, progress: Any) -> ChecksResult:
        result = await super().checks(recipe, settings, progress)
        try:
            while not self.go.is_set():
                await asyncio.sleep(0.01)
        except asyncio.CancelledError:
            self.stopped += 1
            raise
        return result


@pytest.fixture
def backend() -> Counting:
    return Counting()


@pytest.fixture
def client(backend: Counting, tmp_path: Path) -> Any:
    app = create_app(backend, SettingsStore(tmp_path), web_files=None)
    with TestClient(app, base_url="http://127.0.0.1:8765") as client:
        yield client


def until(done: Any) -> None:
    end = time.monotonic() + 5
    while not done():
        assert time.monotonic() < end, "this never happened"
        time.sleep(0.01)


def test_three_files_wait_for_the_check_that_runs(client: TestClient, backend: Counting) -> None:
    job = client.post("/api/checks", json=BODY, headers={"x-tab": "one"}).json()
    wait(client, job, "running")
    with ThreadPoolExecutor(3) as pool:
        files = [pool.submit(client.post, "/api/export/3mf", json=BODY) for _ in range(3)]
        time.sleep(0.2)
        backend.go.set()
        assert [file.result(5).status_code for file in files] == [200] * 3
    wait(client, job, "done")
    assert backend.check_calls == 1


def test_a_file_keeps_the_check_of_a_closed_tab(client: TestClient, backend: Counting) -> None:
    job = client.post("/api/checks", json=BODY).json()
    wait(client, job, "running")
    with ThreadPoolExecutor(1) as pool:
        file = pool.submit(client.post, "/api/export/3mf", json=BODY)
        time.sleep(0.2)
        client.delete(f"/api/jobs/{job['id']}")
        wait(client, job, "cancelled")
        assert not file.done()
        backend.go.set()
        assert file.result(5).status_code == 200
    assert (backend.check_calls, backend.stopped) == (1, 0)


def test_asking_again_goes_on_with_the_same_check(client: TestClient, backend: Counting) -> None:
    first = client.post("/api/checks", json=BODY).json()
    wait(client, first, "running")
    second = client.post("/api/checks", json=BODY).json()
    wait(client, first, "cancelled")
    wait(client, second, "running")
    backend.go.set()
    assert wait(client, second, "done")["checks"]
    assert (backend.check_calls, backend.stopped) == (1, 0)


def test_a_check_that_nobody_waits_for_stops(client: TestClient, backend: Counting) -> None:
    for number in (1, 2):
        job = client.post("/api/checks", json=BODY).json()
        wait(client, job, "running")
        client.delete(f"/api/jobs/{job['id']}")
        until(lambda number=number: backend.stopped == number)
    assert backend.check_calls == 2  # the second one did not join the one that was stopped


def test_the_check_for_a_file_stops_when_the_browser_is_gone(
    backend: Counting, tmp_path: Path
) -> None:
    app = create_app(backend, SettingsStore(tmp_path), web_files=None)
    server = uvicorn.Server(uvicorn.Config(app, host="127.0.0.1", port=0, log_level="error"))
    thread = threading.Thread(target=server.run, daemon=True)
    thread.start()
    try:
        until(lambda: server.started)
        port = server.servers[0].sockets[0].getsockname()[1]
        with pytest.raises(httpx.ReadTimeout):
            httpx.post(f"http://127.0.0.1:{port}/api/export/3mf", json=BODY, timeout=1)
        until(lambda: backend.stopped == 1)
    finally:
        server.should_exit = True
        thread.join(10)


def test_everybody_hears_the_progress_and_the_failure() -> None:
    async def run() -> None:
        shared, heard, go = SharedChecks(), list[tuple[str, float]](), asyncio.Event()

        async def start(progress: Any) -> ChecksResult:
            progress(0.3, "")
            await go.wait()
            progress(0.6, "")
            raise RuntimeError("no result")

        def waiter(name: str) -> asyncio.Task[ChecksResult]:
            return asyncio.create_task(
                shared.get("a", start, lambda share, _: heard.append((name, share)))
            )

        one = waiter("one")
        await asyncio.sleep(0.01)
        two = waiter("two")
        await asyncio.sleep(0.01)
        go.set()
        found = await asyncio.gather(one, two, return_exceptions=True)
        assert [str(error) for error in found] == ["no result"] * 2
        assert heard == [("one", 0.3), ("two", 0.3), ("one", 0.6), ("two", 0.6)]
        assert shared.known("a") is None

    asyncio.run(run())


def test_other_requests_go_on_while_a_report_is_written(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    go = threading.Event()

    def slow_report(*_: Any, **__: Any) -> str:
        assert go.wait(5)
        return "done"

    monkeypatch.setattr(server_app, "make_report", slow_report)
    with ThreadPoolExecutor(1) as pool:
        report = pool.submit(client.post, "/api/report", json=BODY)
        time.sleep(0.2)
        assert client.get("/api/health").status_code == 200
        assert not report.done()
        go.set()
        assert report.result(5).text == "done"
