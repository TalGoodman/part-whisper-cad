"""Workers that crash, hang, or need too much memory. The app must always get an answer."""

import asyncio
import os
import time
from collections.abc import AsyncIterator, Awaitable, Callable
from contextlib import asynccontextmanager
from datetime import date
from pathlib import Path
from typing import Any

import psutil
import pytest

from part_whisper.contracts import (
    CheckSettings,
    ChecksResult,
    PrintDirection,
    PrintResult,
    recipe_hash,
)
from part_whisper.export.drawing import drawing_file
from part_whisper.geometry import build_part
from part_whisper.recipe.schema import Recipe
from part_whisper.worker import Limits, WorkerError, Workers
from tests.geometry.parts import BLOCK, example, recipe

ROOT = Path(__file__).parents[2]
FAKES = {
    "build": "tests.worker.fakes:build",
    "checks": "tests.worker.fakes:checks",
    "lighter": "tests.worker.fakes:lighter",
}
LIGHT = FAKES | {
    "build": "tests.worker.fakes:light_build",
    "describe": "tests.worker.fakes:light_describe",
    "export": "tests.worker.fakes:light_export",
}
"""Without the CAD engine a worker starts much faster. For tests that are not about the engine."""
SETTINGS = CheckSettings()
GIGABYTE = 1 << 30


def named(name: str, size: float = 40) -> Recipe:
    return Recipe.model_validate(recipe({**BLOCK, "size": [size, 30, 20]}) | {"name": name})


@asynccontextmanager
async def running(light: bool = False, **limits: Any) -> AsyncIterator[Workers]:
    functions = LIGHT if light else FAKES
    workers = Workers(
        limits=Limits(**limits), functions=functions, environment={"PYTHONPATH": str(ROOT)}
    )
    await workers.start()
    try:
        yield workers
    finally:
        await workers.stop()


def run(test: Callable[[], Awaitable[None]]) -> None:
    asyncio.run(asyncio.wait_for(test(), 150))


def quiet(share: float, text: str) -> None:
    pass


def row(result: ChecksResult, name: str) -> str:
    return next(row.got for row in result.rows if row.id == name)


async def failure(work: Awaitable[Any]) -> str:
    with pytest.raises(WorkerError) as error:
        await work
    assert error.value.problem.message.endswith(".")
    return error.value.problem.code


def test_the_real_functions() -> None:
    """Without stand-ins: build, export, and a clear message while there are no checks."""

    async def test() -> None:
        workers = Workers()
        await workers.start()
        try:
            bracket = example("wall_bracket")
            result = await workers.build(bracket)
            assert result.ok
            assert result.measurements is not None
            assert result.measurements.volume_mm3 == pytest.approx(34840.957, rel=1e-4)
            assert result.build_seconds > 0
            assert await workers.build(bracket) is result
            assert (await workers.export(bracket, "step")).startswith(b"ISO-10303-21;")
            renamed = bracket.model_copy(update={"name": "Another name"})
            assert b"# Another name" in await workers.export(renamed, "script")
            # The drawing is the same in another process, where names in sets have another order.
            before = date.today()
            drawing = await workers.export(renamed, "pdf")
            part = build_part(renamed)
            assert drawing in {drawing_file(part, day) for day in (before, date.today())}
            assert await failure(workers.export(bracket, "3mf")) == "no_print_direction"
            printing = PrintResult(
                recipe_hash=recipe_hash(bracket),
                status="ok",
                headline="Prints without supports",
                chosen="z+",
                directions=[
                    PrintDirection(
                        id="z+",
                        up=(0, 0, 1),
                        label="standing as drawn",
                        overhang_mm2=0,
                        bed_contact_mm2=1,
                        height_mm=60,
                        fits_printer=True,
                        needs_supports=False,
                    )
                ],
            )
            assert (await workers.export(bracket, "3mf", printing)).startswith(b"PK")

            broken = named("x", size=5000)
            result = await workers.build(broken)
            assert not result.ok
            assert result.mesh is None
            assert [problem.code for problem in result.problems] == ["bad_size"]
            assert await failure(workers.export(broken, "stl")) == "bad_size"
        finally:
            await workers.stop()

    run(test)


def test_checks_get_the_part_the_settings_and_progress(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("PW_TEST_API_KEY", "secret")
    monkeypatch.setenv("PW_TEST_COLOR", "green")
    seen: list[tuple[float, str]] = []

    async def test() -> None:
        async with running() as workers:
            settings = CheckSettings(safety_factor_plastic=4)
            result = await workers.checks(named("check noise"), settings, lambda *x: seen.append(x))
            assert row(result, "volume") == "24000"
            assert row(result, "pid") != str(os.getpid())
            assert row(result, "keys") == "PW_TEST_COLOR"
            assert result.stress.reason == "4"
            lighter = await workers.lighter(named("x"), SETTINGS, quiet)
            assert lighter.before_g == pytest.approx(24000)
            assert await failure(workers.checks(named("x", size=0), SETTINGS, quiet)) == "bad_size"
            assert (
                await failure(workers.checks(named("check error"), SETTINGS, quiet)) == "internal"
            )

    run(test)
    assert seen == [(0.1, "Starting"), (1.0, "Done")]


def test_a_crash_while_building() -> None:
    async def test() -> None:
        async with running() as workers:
            result = await workers.build(named("build crash"))
            assert not result.ok
            assert [problem.code for problem in result.problems] == ["crashed"]
            assert result.recipe_hash
            assert (await workers.build(named("x"))).ok

    run(test)


@pytest.mark.parametrize("name", ["check crash in C", "check leave"])
def test_a_crash_while_checking(name: str) -> None:
    async def test() -> None:
        async with running() as workers:
            assert await failure(workers.checks(named(name), SETTINGS, quiet)) == "crashed"
            assert row(await workers.checks(named("x"), SETTINGS, quiet), "volume") == "24000"

    run(test)


@pytest.mark.parametrize("name", ["build hang", "build hang in C"])
def test_a_build_that_hangs_ends_at_the_time_limit(name: str) -> None:
    async def test() -> None:
        async with running(light=True, build=1.5) as workers:
            start = time.perf_counter()
            result = await workers.build(named(name))
            assert time.perf_counter() - start < 6
            assert [problem.code for problem in result.problems] == ["too_slow"]
            assert "1.5 seconds" in result.problems[0].message
            assert (await workers.build(named("x"))).ok

    run(test)


def test_a_check_that_hangs_ends_at_the_time_limit() -> None:
    async def test() -> None:
        async with running(light=True, checks=1.5) as workers:
            work = workers.checks(named("check hang in C"), SETTINGS, quiet)
            assert await failure(work) == "too_slow"

    run(test)


def test_too_much_memory_gives_a_message() -> None:
    async def test() -> None:
        async with running(build_memory=2 * GIGABYTE, check_memory=2 * GIGABYTE) as workers:
            result = await workers.build(named("build memory"))
            assert [problem.code for problem in result.problems] == ["too_much_memory"]
            assert await failure(workers.checks(named("check memory"), SETTINGS, quiet)) == (
                "too_much_memory"
            )
            assert (await workers.build(named("x"))).ok

    run(test)


def test_the_memory_is_watched_without_help_of_the_system(monkeypatch: pytest.MonkeyPatch) -> None:
    """The way on macOS, which has no hard limit: the app looks and ends the process."""
    monkeypatch.setattr("part_whisper.worker.workers.make_job", lambda limit: None)

    async def test() -> None:
        async with running(light=True, check_memory=2 * GIGABYTE) as workers:
            code = await failure(workers.checks(named("check memory"), SETTINGS, quiet))
            assert code == "too_much_memory"

    run(test)


@pytest.mark.parametrize(("name", "same"), [("slow", True), ("hang", False), ("hang in C", False)])
def test_cancelling_makes_room_for_the_next_job(name: str, same: bool) -> None:
    async def test() -> None:
        async with running(light=True) as workers:
            before = row(await workers.checks(named("x"), SETTINGS, quiet), "pid")
            started = asyncio.Event()
            job = asyncio.create_task(
                workers.checks(named(f"check {name}"), SETTINGS, lambda *_: started.set())
            )
            await started.wait()
            start = time.perf_counter()
            job.cancel()
            with pytest.raises(asyncio.CancelledError):
                await job
            assert time.perf_counter() - start < 0.5
            after = row(await workers.checks(named("y"), SETTINGS, quiet), "pid")
            # A job that listens keeps the warm worker. One that does not listen loses it.
            assert (after == before) is same

    run(test)


def test_a_waiting_job_can_be_cancelled() -> None:
    async def test() -> None:
        async with running(light=True) as workers:
            started = asyncio.Event()
            first = asyncio.create_task(
                workers.checks(named("check slow"), SETTINGS, lambda *_: started.set())
            )
            await started.wait()
            second = asyncio.create_task(workers.checks(named("x"), SETTINGS, quiet))
            third = asyncio.create_task(workers.checks(named("y"), SETTINGS, quiet))
            await asyncio.sleep(0.05)
            second.cancel()
            first.cancel()
            assert row(await third, "volume") == "24000"
            assert second.cancelled()

    run(test)


def test_builds_go_on_while_a_check_hangs() -> None:
    async def test() -> None:
        async with running(light=True) as workers:
            started = asyncio.Event()
            job = asyncio.create_task(
                workers.checks(named("check hang in C"), SETTINGS, lambda *_: started.set())
            )
            await started.wait()
            results = await asyncio.gather(
                *(workers.build(named("x", size=size)) for size in (20, 30, 50))
            )
            assert [r.measurements.size[0] for r in results if r.measurements] == [20, 30, 50]
            job.cancel()

    run(test)


def test_a_worker_that_dies_while_it_waits_is_replaced() -> None:
    async def test() -> None:
        async with running(light=True) as workers:
            pid = int(row(await workers.checks(named("x"), SETTINGS, quiet), "pid"))
            psutil.Process(pid).kill()
            result = await workers.checks(named("x"), SETTINGS, quiet)
            assert int(row(result, "pid")) != pid

    run(test)


def test_a_worker_that_keeps_much_memory_is_replaced_after_its_job() -> None:
    async def test() -> None:
        async with running(light=True, check_memory=2 * GIGABYTE) as workers:
            first = int(row(await workers.checks(named("x"), SETTINGS, quiet), "pid"))
            full = await workers.checks(named("check keep"), SETTINGS, quiet)
            assert int(row(full, "pid")) == first, "A normal job leaves the process as it is."
            after = await workers.checks(named("x"), SETTINGS, quiet)
            assert int(row(after, "pid")) != first

    run(test)


def test_a_cancelled_job_that_keeps_much_memory_also_gets_a_new_worker() -> None:
    async def test() -> None:
        async with running(light=True, check_memory=2 * GIGABYTE) as workers:
            first = int(row(await workers.checks(named("x"), SETTINGS, quiet), "pid"))
            full = asyncio.Event()
            job = asyncio.create_task(
                workers.checks(
                    named("check keep slow"),
                    SETTINGS,
                    lambda _, text: full.set() if text.startswith("Step") else None,
                )
            )
            await full.wait()
            job.cancel()
            with pytest.raises(asyncio.CancelledError):
                await job
            after = await workers.checks(named("x"), SETTINGS, quiet)
            assert int(row(after, "pid")) != first

    run(test)


def test_stopping_leaves_no_process_behind() -> None:
    async def test() -> None:
        before = {child.pid for child in psutil.Process().children(recursive=True)}
        async with running(light=True) as workers:
            await workers.checks(named("x"), SETTINGS, quiet)
            job = asyncio.create_task(workers.checks(named("check hang"), SETTINGS, quiet))
            await asyncio.sleep(0.3)
            new = [p for p in psutil.Process().children(recursive=True) if p.pid not in before]
            assert len(new) >= 2
        with pytest.raises((WorkerError, asyncio.CancelledError)):
            await job
        _, alive = psutil.wait_procs(new, timeout=5)
        assert not alive
        assert await failure(workers.checks(named("x"), SETTINGS, quiet)) == "stopped"

    run(test)


def test_a_worker_that_can_not_start_has_a_message() -> None:
    async def test() -> None:
        workers = Workers(limits=Limits(start=0.05))
        assert await failure(workers.start()) == "no_worker"
        await workers.stop()

    run(test)
