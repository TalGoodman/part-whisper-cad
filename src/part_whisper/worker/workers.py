"""The two worker processes, seen from the app.

The build worker answers the sliders. The check worker does the slow calculations. A worker that
crashes, hangs or needs too much memory is ended and started again. The app keeps running and the
user gets one clear sentence.

Owner: geometry.
"""

from __future__ import annotations

import asyncio
import contextlib
import json
import logging
import os
import re
import signal
import subprocess
import sys
import threading
from collections import OrderedDict, deque
from collections.abc import Callable, Mapping
from dataclasses import dataclass, field
from typing import IO, Any, Literal

from part_whisper.contracts import (
    BuildResult,
    CheckSettings,
    ChecksResult,
    LighterResult,
    PrintResult,
    Problem,
    recipe_hash,
)
from part_whisper.recipe.schema import Recipe
from part_whisper.worker.limits import make_job, memory_of
from part_whisper.worker.wire import read_message, write_message

log = logging.getLogger(__name__)

Progress = Callable[[float, str], None]
GIGABYTE = 1 << 30
KEEP_RESULTS = 24
GRACE = 1.5
"""Seconds that a cancelled job gets to stop by itself"""
WATCH_EVERY = 0.2
"""Seconds between two looks at the memory of a working process"""

FUNCTIONS: dict[str, str] = {
    "build": "part_whisper.geometry:build_part",
    "describe": "part_whisper.geometry:describe",
    "export": "part_whisper.export:export_part",
    "checks": "part_whisper.checks:run_checks",
    "lighter": "part_whisper.checks:make_lighter",
}
"""Loaded by name inside the workers, so the app itself never loads the CAD libraries"""

_DOING = {
    "build": "build this part",
    "export": "write this file",
    "checks": "check this part",
    "lighter": "search for a lighter part",
}
_SECRET = re.compile(r"KEY|TOKEN|SECRET|PASSWORD|CREDENTIAL", re.IGNORECASE)


@dataclass(frozen=True, slots=True)
class Limits:
    """Time in seconds and memory in bytes."""

    start: float = 120.0
    build: float = 20.0
    export: float = 60.0
    checks: float = 180.0
    lighter: float = 900.0
    build_memory: int = 3 * GIGABYTE
    check_memory: int = 6 * GIGABYTE


class WorkerError(Exception):
    """A job gave no result. The message is written for the user."""

    def __init__(self, problem: Problem) -> None:
        super().__init__(problem.message)
        self.problem = problem


def _failure(code: str, message: str) -> WorkerError:
    return WorkerError(Problem(level="error", code=code, message=message))


@dataclass(slots=True)
class _Job:
    number: int
    name: str
    done: asyncio.Future[bytes]
    progress: Progress | None
    begun: bool = False
    """True when the process has read the job"""
    answered: asyncio.Event = field(default_factory=asyncio.Event)
    """Set when the process is free again, or gone"""


class _NotBegun(Exception):
    """The process was gone before it read the job, so it is not the fault of the job."""


class _Process:
    """One running process with its threads. It is never used again after its end."""

    def __init__(
        self,
        name: str,
        options: dict[str, Any],
        environment: Mapping[str, str],
        on_message: Callable[[_Process, dict[str, Any] | bytes | None], None],
    ) -> None:
        self.name = name
        self.ready = False
        self.reason: Literal["", "time", "memory", "cancelled", "stopped"] = ""
        """Why the app ended it"""
        self._loop = asyncio.get_running_loop()
        self._on_message = on_message
        self._last_words: deque[str] = deque(maxlen=40)
        self._job = make_job(options["memory"])
        command = [sys.executable, "-m", "part_whisper.worker.child", json.dumps(options)]
        extra: dict[str, Any] = {"start_new_session": True}
        variables = {k: v for k, v in os.environ.items() if not _SECRET.search(k)}
        variables |= {"PYTHONUTF8": "1", "PYTHONSAFEPATH": "1", **environment}
        if sys.platform == "win32":
            extra = {"creationflags": subprocess.CREATE_NO_WINDOW}
            base = getattr(sys, "_base_executable", sys.executable)
            if base != sys.executable:
                # The python.exe of a virtual environment only starts the real one as a second
                # process. Start the real one directly, in the same way as multiprocessing does.
                command[0] = base
                variables["__PYVENV_LAUNCHER__"] = sys.executable
        self._process = subprocess.Popen(  # noqa: S603 - our own module, no text from outside
            command,
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            env=variables,
            **extra,
        )
        self.pid = self._process.pid
        if self._job is not None:
            self._job.add(self.pid)
        for target, stream in (
            (self._read_messages, self._process.stdout),
            (self._read_log, self._process.stderr),
        ):
            threading.Thread(target=target, args=(stream,), daemon=True, name=name).start()

    @property
    def alive(self) -> bool:
        return not self.reason and self._process.poll() is None

    def send(self, message: dict[str, Any]) -> None:
        """Raises OSError when the process is gone."""
        if self._process.stdin is None:
            raise BrokenPipeError
        write_message(self._process.stdin, message)

    def _read_messages(self, stream: IO[bytes]) -> None:
        while True:
            try:
                message = read_message(stream)
            except (OSError, ValueError):
                message = None
            if message is None:
                self._process.wait()
            with contextlib.suppress(RuntimeError):  # the app has already ended
                self._loop.call_soon_threadsafe(self._on_message, self, message)
            if message is None:
                return

    def _read_log(self, stream: IO[bytes]) -> None:
        for line in stream:
            self._last_words.append(line.decode("utf-8", "replace").rstrip()[:500])

    def learn_pid(self, pid: int) -> None:
        """The process tells its own number, in case a launcher stands in between."""
        if pid != self.pid:
            self.pid = pid
            if self._job is not None:
                self._job.add(pid)

    def memory(self) -> int:
        return memory_of(self.pid)

    def was_full(self) -> bool:
        return self._job is not None and self._job.was_full()

    def end(self, reason: Literal["time", "memory", "cancelled", "stopped"]) -> None:
        if not self.reason:
            self.reason = reason
        if self._job is not None:
            self._job.close()
        if sys.platform != "win32" and self._process.poll() is None:
            with contextlib.suppress(OSError):
                os.killpg(self._process.pid, signal.SIGKILL)
        with contextlib.suppress(OSError):
            self._process.kill()

    def report(self) -> None:
        code = self._process.poll()
        log.warning(
            "The %s worker ended (code %s).\n%s", self.name, code, "\n".join(self._last_words)
        )


class _Worker:
    """Keeps one process alive and gives it one job after the other."""

    def __init__(
        self, name: str, options: dict[str, Any], start_limit: float, environment: Mapping[str, str]
    ) -> None:
        self.name = name
        self._options = options
        self._memory_limit: int = options["memory"]
        self._start_limit = start_limit
        self._environment = environment
        self._turn = asyncio.Lock()
        self._process: _Process | None = None
        self._starting: asyncio.Task[_Process] | None = None
        self._ready: asyncio.Future[None] | None = None
        self._job: _Job | None = None
        self._has_result = False
        self._number = 0
        self._stopped = True
        self._tidying: set[asyncio.Task[None]] = set()

    # ---- life

    async def start(self) -> None:
        self._stopped = False
        await self._running()

    async def stop(self) -> None:
        self._stopped = True
        if self._starting is not None:
            self._starting.cancel()
        if self._process is not None:
            self._process.end("stopped")
        for task in list(self._tidying):
            task.cancel()
        await asyncio.gather(*self._tidying, return_exceptions=True)
        if self._job is not None and not self._job.done.done():
            self._job.done.set_exception(_failure("stopped", "PartWhisper is closing."))

    async def _running(self) -> _Process:
        """The process, started again if it is gone."""
        if self._stopped:
            raise _failure("stopped", "PartWhisper is closing.")
        if self._process is not None and self._process.ready and self._process.alive:
            return self._process
        if self._starting is None or self._starting.done():
            self._starting = asyncio.create_task(self._start())
        # A cancelled job must not stop the start that the next job needs.
        return await asyncio.shield(self._starting)

    async def _start(self) -> _Process:
        self._ready = asyncio.get_running_loop().create_future()
        try:
            process = _Process(self.name, self._options, self._environment, self._on_message)
        except OSError as error:
            log.exception("The %s worker can't be started", self.name)
            raise _failure("no_worker", _NO_START) from error
        self._process = process
        try:
            await asyncio.wait_for(self._ready, self._start_limit)
        except (TimeoutError, WorkerError) as error:
            process.end("time")
            process.report()
            raise _failure("no_worker", _NO_START) from error
        except asyncio.CancelledError:
            process.end("stopped")
            raise
        process.ready = True
        return process

    def _restart_soon(self) -> None:
        """Start again in the background, so that the next job does not have to wait for it."""
        if not self._stopped and (self._starting is None or self._starting.done()):
            self._starting = asyncio.create_task(self._start())
            self._starting.add_done_callback(_look_at)

    # ---- messages from the process

    def _on_message(self, process: _Process, message: dict[str, Any] | bytes | None) -> None:
        if process is not self._process:
            return  # an old process that was replaced
        job = self._job
        if message is None:
            self._gone(process)
        elif isinstance(message, bytes):
            if job is not None and self._has_result:
                self._has_result = False
                if not job.done.done():
                    job.done.set_result(message)
                job.answered.set()
        elif "pid" in message:
            process.learn_pid(message["pid"])
        elif "ready" in message:
            if self._ready is not None and not self._ready.done():
                self._ready.set_result(None)
        elif job is not None and message.get("id") == job.number:
            self._answer(job, message)

    def _answer(self, job: _Job, message: dict[str, Any]) -> None:
        job.begun = True
        if "begun" in message:
            return
        if "progress" in message:
            if job.progress is not None and not job.done.done():
                job.progress(message["progress"], message["text"])
            return
        if "result" in message:
            self._has_result = True  # the bytes come next
            return
        if not job.done.done():
            if "problem" in message:
                error = WorkerError(Problem.model_validate(message["problem"]))
            elif message.get("failed") == "memory":
                error = self._memory_failure(job.name)
            elif "cancelled" in message:
                error = _failure("cancelled", "Stopped.")
            else:
                error = _failure(
                    "internal",
                    f"PartWhisper could not {_DOING[job.name]}. Change a size a little and try "
                    "again.",
                )
            job.done.set_exception(error)
        job.answered.set()

    def _gone(self, process: _Process) -> None:
        """The process has ended, by itself or by us."""
        if process.reason not in {"stopped", "cancelled"}:
            process.report()
        full = process.reason == "memory" or process.was_full()
        by_itself = not process.reason
        process.end("stopped")
        if self._ready is not None and not self._ready.done():
            self._ready.set_exception(_failure("no_worker", _NO_START))
        job = self._job
        if job is not None:
            if not job.done.done():
                if not job.begun and by_itself:
                    job.done.set_exception(_NotBegun())
                elif full:
                    job.done.set_exception(self._memory_failure(job.name))
                else:
                    job.done.set_exception(
                        _failure(
                            "crashed",
                            f"The CAD engine stopped while it tried to {_DOING[job.name]}. It was "
                            "started again. Change a size a little and try again.",
                        )
                    )
            job.answered.set()
        if process.ready:
            self._restart_soon()

    def _memory_failure(self, name: str) -> WorkerError:
        size = f"{self._memory_limit / GIGABYTE:.1f}".removesuffix(".0")
        return _failure(
            "too_much_memory",
            f"It takes more than {size} GB of memory to {_DOING[name]}. Try a simpler part, "
            "or less extreme sizes.",
        )

    # ---- jobs

    async def do(
        self, name: str, request: dict[str, Any], seconds: float, progress: Progress | None = None
    ) -> bytes:
        """Run one job. Raises WorkerError with one clear sentence when there is no result."""
        for _ in range(2):
            with contextlib.suppress(_NotBegun):
                return await self._try(name, request, seconds, progress)
        raise _failure("no_worker", _NO_START)

    async def _try(
        self, name: str, request: dict[str, Any], seconds: float, progress: Progress | None
    ) -> bytes:
        await self._turn.acquire()
        job: _Job | None = None
        try:
            process = await self._running()
            self._number += 1
            done: asyncio.Future[bytes] = asyncio.get_running_loop().create_future()
            done.add_done_callback(_look_at)
            job = self._job = _Job(self._number, name, done, progress)
            self._has_result = False
            # When this fails, the process is gone, and the end of its messages says so.
            with contextlib.suppress(OSError):
                process.send({"id": job.number, "do": name, "seconds": seconds, **request})
            return await self._wait(process, job, seconds)
        finally:
            if job is not None and job.answered.is_set():
                self._replace_when_full()
            if job is None or job.answered.is_set() or self._stopped:
                self._job = None
                self._turn.release()
            else:
                # Cancelled in the middle of the work. The next job waits until this one is over.
                task = asyncio.create_task(self._wind_down(job))
                self._tidying.add(task)
                task.add_done_callback(self._tidying.discard)

    async def _wait(self, process: _Process, job: _Job, seconds: float) -> bytes:
        """Wait for the answer, and watch the time and the memory."""
        loop = asyncio.get_running_loop()
        end = loop.time() + seconds
        while True:
            left = end - loop.time()
            await asyncio.wait({job.done}, timeout=max(0.0, min(left, WATCH_EVERY)))
            if job.done.done():
                return job.done.result()
            if loop.time() >= end:
                process.end("time")
                await job.answered.wait()
                raise _failure(
                    "too_slow",
                    f"It takes longer than {seconds:g} seconds to {_DOING[job.name]}. Try a "
                    "simpler part, or less extreme sizes.",
                )
            if process.memory() > self._memory_limit:
                process.end("memory")

    def _replace_when_full(self) -> None:
        """A solver that fails does not always give its memory back. The next part would then have
        less room, and could get another result than in a new process."""
        process = self._process
        if process is not None and process.alive and process.memory() > self._memory_limit / 3:
            process.end("stopped")  # its end starts the next one

    async def _wind_down(self, job: _Job) -> None:
        """Ask a cancelled job to stop. End the process if it does not listen."""
        process = self._process
        try:
            if process is not None:
                with contextlib.suppress(OSError):
                    process.send({"cancel": job.number})
                try:
                    await asyncio.wait_for(job.answered.wait(), GRACE)
                except TimeoutError:
                    process.end("cancelled")
                    await job.answered.wait()
                self._replace_when_full()
        finally:
            self._job = None
            self._turn.release()


_NO_START = (
    "The CAD engine of PartWhisper could not be started. Close PartWhisper and start it again."
)


def _look_at(future: asyncio.Future[Any]) -> None:
    """Python complains about errors that nobody reads. The next job reports them."""
    if not future.cancelled():
        future.exception()


class Workers:
    """What the server uses. All functions may be called at the same time."""

    def __init__(
        self,
        limits: Limits | None = None,
        functions: Mapping[str, str] | None = None,
        environment: Mapping[str, str] | None = None,
    ) -> None:
        """`functions` and `environment` are only changed by tests."""
        self._limits = limits = limits or Limits()
        names = {**FUNCTIONS, **(functions or {})}
        self._builder = _Worker(
            "build",
            {
                "functions": names,
                "warm_up": ["describe", "export"],
                "memory": limits.build_memory,
                "background": False,
            },
            limits.start,
            environment or {},
        )
        self._checker = _Worker(
            "check",
            {
                "functions": names,
                "warm_up": ["describe", "checks"],
                "memory": limits.check_memory,
                "background": True,
            },
            limits.start,
            environment or {},
        )
        self._results: OrderedDict[str, BuildResult] = OrderedDict()
        self._second: asyncio.Task[None] | None = None

    async def start(self) -> None:
        """Returns when parts can be built. The check worker gets ready in the background."""
        self._second = asyncio.create_task(self._checker.start())
        self._second.add_done_callback(_look_at)
        await self._builder.start()

    async def stop(self) -> None:
        await asyncio.gather(self._builder.stop(), self._checker.stop())
        if self._second is not None:
            self._second.cancel()
            await asyncio.gather(self._second, return_exceptions=True)

    async def build(self, recipe: Recipe) -> BuildResult:
        """Build and measure a part. Always gives a result, with a problem when it failed."""
        mark = recipe_hash(recipe)
        known = self._results.get(mark)
        if known is not None:
            self._results.move_to_end(mark)
            return known
        try:
            answer = await self._builder.do(
                "build", {"recipe": recipe.model_dump_json()}, self._limits.build
            )
        except WorkerError as error:
            return BuildResult(recipe_hash=mark, ok=False, problems=[error.problem])
        result = BuildResult.model_validate_json(answer)
        self._results[mark] = result
        while len(self._results) > KEEP_RESULTS:
            self._results.popitem(last=False)
        return result

    async def export(
        self,
        recipe: Recipe,
        kind: Literal["step", "stl", "3mf", "pdf", "script"],
        printing: PrintResult | None = None,
    ) -> bytes:
        """The part as a file. Raises WorkerError when there is no part.

        3MF needs the finished print check of this part, because the part lies there as printed.
        """
        request = {"recipe": recipe.model_dump_json(), "kind": kind}
        if printing is not None:
            request["printing"] = printing.model_dump_json(exclude={"overhang_triangles"})
        return await self._builder.do("export", request, self._limits.export)

    async def checks(
        self, recipe: Recipe, settings: CheckSettings, progress: Progress
    ) -> ChecksResult:
        """Strength and print check. Raises WorkerError when they could not run."""
        answer = await self._checker.do(
            "checks",
            {"recipe": recipe.model_dump_json(), "settings": settings.model_dump_json()},
            self._limits.checks,
            progress,
        )
        return ChecksResult.model_validate_json(answer)

    async def lighter(
        self, recipe: Recipe, settings: CheckSettings, progress: Progress
    ) -> LighterResult:
        """Search for a lighter version. Raises WorkerError when it could not run."""
        answer = await self._checker.do(
            "lighter",
            {"recipe": recipe.model_dump_json(), "settings": settings.model_dump_json()},
            self._limits.lighter,
            progress,
        )
        return LighterResult.model_validate_json(answer)
