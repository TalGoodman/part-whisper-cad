"""Checks that several requests wait for: the one of a tab, another tab and a 3MF file.

One part with one set of settings is calculated only once at a time. The calculation goes on while
anybody waits for it, and stops when nobody does.
"""

from __future__ import annotations

import asyncio
from collections import OrderedDict
from collections.abc import Awaitable, Callable

from part_whisper.contracts import ChecksResult
from part_whisper.server.jobs import Progress

KEEP = 24
"""Results that are remembered"""


class _Running:
    def __init__(self) -> None:
        self.task: asyncio.Task[ChecksResult]
        self.waiting: list[Progress] = []
        self.last: tuple[float, str] | None = None

    def progress(self, share: float, message: str) -> None:
        self.last = share, message
        for tell in list(self.waiting):
            tell(share, message)


class SharedChecks:
    def __init__(self) -> None:
        self._known: OrderedDict[str, ChecksResult] = OrderedDict()
        self._running: dict[str, _Running] = {}

    def known(self, key: str) -> ChecksResult | None:
        if key in self._known:
            self._known.move_to_end(key)
        return self._known.get(key)

    async def get(
        self,
        key: str,
        start: Callable[[Progress], Awaitable[ChecksResult]],
        progress: Progress,
    ) -> ChecksResult:
        """`start` is only called when no check with this key is known or running."""
        if result := self.known(key):
            return result
        running = self._running.get(key)
        if running is None:
            running = self._running[key] = _Running()
            running.task = asyncio.create_task(self._run(key, start, running))
        elif running.last:
            progress(*running.last)
        running.waiting.append(progress)
        try:
            # Without the shield, the first one that stops waiting would stop it for everybody.
            return await asyncio.shield(running.task)
        finally:
            running.waiting.remove(progress)
            # A new request of the same tab may take the place of this one in the same moment.
            asyncio.get_running_loop().call_soon(self._stop_if_alone, key, running)

    async def _run(
        self, key: str, start: Callable[[Progress], Awaitable[ChecksResult]], running: _Running
    ) -> ChecksResult:
        try:
            result = await start(running.progress)
        finally:
            self._forget(key, running)
        self._known[key] = result
        while len(self._known) > KEEP:
            self._known.popitem(last=False)
        return result

    def _stop_if_alone(self, key: str, running: _Running) -> None:
        if not running.waiting and not running.task.done():
            self._forget(key, running)  # the next request starts anew
            running.task.cancel()

    def _forget(self, key: str, running: _Running) -> None:
        if self._running.get(key) is running:
            del self._running[key]

    async def stop(self) -> None:
        tasks = [running.task for running in self._running.values()]
        for task in tasks:
            task.cancel()
        await asyncio.gather(*tasks, return_exceptions=True)
