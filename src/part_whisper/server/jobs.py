"""Slow work in the background: the checks and the search for a lighter part.

In each browser tab only the newest job of a kind runs. A new one cancels the one before, because
its part is outdated. Tabs don't stop the work of each other, unless one no longer asks for it.
"""

from __future__ import annotations

import asyncio
import logging
import secrets
import time
from collections import OrderedDict
from collections.abc import Awaitable, Callable
from typing import Literal

from part_whisper.contracts import ChecksResult, LighterResult
from part_whisper.server.models import Job
from part_whisper.worker import WorkerError

log = logging.getLogger(__name__)

Kind = Literal["checks", "lighter"]
Progress = Callable[[float, str], None]
Work = Callable[[Progress], Awaitable[ChecksResult | LighterResult]]
KEEP = 40
FORGOTTEN = 90.0
"""Seconds without a question for a job. Hidden tabs still ask about once a minute."""


class JobStore:
    def __init__(self) -> None:
        self._jobs: OrderedDict[str, Job] = OrderedDict()
        self._tasks: dict[str, asyncio.Task[None]] = {}
        self._tabs: dict[str, str] = {}
        self._asked: dict[str, float] = {}

    def start(self, kind: Kind, recipe_hash: str, work: Work, tab: str = "") -> Job:
        for other_id in list(self._tasks):
            same = self._jobs[other_id].kind == kind and self._tabs[other_id] == tab
            if same or time.monotonic() - self._asked[other_id] > FORGOTTEN:
                self.cancel(other_id)
        job = Job(id=secrets.token_urlsafe(12), kind=kind, recipe_hash=recipe_hash, state="waiting")
        self._jobs[job.id] = job
        task = asyncio.create_task(self._run(job, work))
        self._tasks[job.id] = task
        self._tabs[job.id] = tab
        self._asked[job.id] = time.monotonic()
        task.add_done_callback(lambda _: self._ended(job.id))
        self._forget_old()
        return job

    def _ended(self, job_id: str) -> None:
        for known in (self._tasks, self._tabs, self._asked):
            known.pop(job_id, None)

    def _forget_old(self) -> None:
        """Keep the results of the last jobs. Work that still runs is never forgotten."""
        done = [job_id for job_id in self._jobs if job_id not in self._tasks]
        for job_id in done[: max(0, len(self._jobs) - KEEP)]:
            del self._jobs[job_id]

    def finished(self, kind: Kind, recipe_hash: str, result: ChecksResult) -> Job:
        """A job whose result is already known."""
        job = Job(
            id=secrets.token_urlsafe(12),
            kind=kind,
            recipe_hash=recipe_hash,
            state="done",
            progress=1,
            checks=result,
        )
        self._jobs[job.id] = job
        self._forget_old()
        return job

    def get(self, job_id: str) -> Job | None:
        if job_id in self._asked:
            self._asked[job_id] = time.monotonic()
        return self._jobs.get(job_id)

    def cancel(self, job_id: str) -> Job | None:
        job = self._jobs.get(job_id)
        task = self._tasks.get(job_id)
        if job is not None and task is not None and job.state in {"waiting", "running"}:
            job.state = "cancelled"
            job.message = "Stopped."
            task.cancel()
        return job

    def cancel_outdated(self, kind: Kind, recipe_hash: str, tab: str = "") -> None:
        """Stop work on a part that this tab no longer shows."""
        for job_id in list(self._tasks):
            job = self._jobs[job_id]
            if self._tabs[job_id] == tab and job.kind == kind and job.recipe_hash != recipe_hash:
                self.cancel(job_id)

    async def stop(self) -> None:
        tasks = list(self._tasks.values())
        for job_id in list(self._tasks):
            self.cancel(job_id)
        await asyncio.gather(*tasks, return_exceptions=True)

    async def _run(self, job: Job, work: Work) -> None:
        def progress(share: float, message: str) -> None:
            if job.state == "running":
                job.progress = min(max(share, job.progress), 1.0)
                job.message = message

        if job.state == "cancelled":
            return
        job.state = "running"
        try:
            result = await work(progress)
        except asyncio.CancelledError:
            job.state = "cancelled"
            raise
        except WorkerError as error:
            job.state = "failed"
            job.message = error.problem.message
            return
        except Exception:
            log.exception("A background job failed")
            job.state = "failed"
            job.message = "This could not be calculated. Change the part a little and try again."
            return
        if isinstance(result, ChecksResult):
            job.checks = result
        else:
            job.lighter = result
        job.progress = 1.0
        job.message = ""
        job.state = "done"
