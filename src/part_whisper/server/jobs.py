"""Slow work in the background: the checks and the search for a lighter part.

Only the newest job of a kind runs. A new one cancels the one before, because its part is outdated.
"""

from __future__ import annotations

import asyncio
import logging
import secrets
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


class JobStore:
    def __init__(self) -> None:
        self._jobs: OrderedDict[str, Job] = OrderedDict()
        self._tasks: dict[str, asyncio.Task[None]] = {}

    def start(self, kind: Kind, recipe_hash: str, work: Work) -> Job:
        for other in list(self._jobs.values()):
            if other.kind == kind and other.state in {"waiting", "running"}:
                self.cancel(other.id)
        job = Job(id=secrets.token_urlsafe(12), kind=kind, recipe_hash=recipe_hash, state="waiting")
        self._jobs[job.id] = job
        task = asyncio.create_task(self._run(job, work))
        self._tasks[job.id] = task
        task.add_done_callback(lambda _: self._tasks.pop(job.id, None))
        while len(self._jobs) > KEEP:
            self._jobs.popitem(last=False)
        return job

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
        return job

    def get(self, job_id: str) -> Job | None:
        return self._jobs.get(job_id)

    def cancel(self, job_id: str) -> Job | None:
        job = self._jobs.get(job_id)
        task = self._tasks.get(job_id)
        if job is not None and task is not None and job.state in {"waiting", "running"}:
            job.state = "cancelled"
            job.message = "Stopped."
            task.cancel()
        return job

    def cancel_outdated(self, kind: Kind, recipe_hash: str) -> None:
        """Stop work on a part that is no longer shown."""
        for job in list(self._jobs.values()):
            if job.kind == kind and job.recipe_hash != recipe_hash:
                self.cancel(job.id)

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
