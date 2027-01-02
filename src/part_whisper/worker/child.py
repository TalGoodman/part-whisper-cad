"""The inside of a worker process. Started by `Workers`, never by hand.

It does one job after the other. A second thread listens for "cancel", and ends the process when
the app is gone.

Owner: geometry.
"""

from __future__ import annotations

import faulthandler
import json
import math
import os
import queue
import sys
import threading
import time
import traceback
from collections import OrderedDict
from collections.abc import Callable
from dataclasses import replace
from importlib import import_module
from typing import IO, Any

from part_whisper.worker.limits import limit_own_memory, lower_own_priority
from part_whisper.worker.wire import read_message, write_message

KEEP_PARTS = 4
PROGRESS_EVERY = 0.1
"""Shortest time between two progress messages in seconds"""
LAST_RESORT = 20.0
"""The process ends itself this many seconds after its time limit, if the app did not do it"""

_WARM_UP = {
    "name": "Warm-up",
    "summary": "Loads the CAD libraries before the first real part.",
    "parameters": [
        {
            "id": "width",
            "label": "Width",
            "value": 20,
            "min": 10,
            "max": 30,
            "measure": {"kind": "size", "axis": "x"},
        }
    ],
    "features": [
        {"id": "body", "type": "profile", "shape": "l", "width": "width"}
        | {"depth": 20, "height": 20, "thickness": 4},
        {"id": "hole", "type": "hole", "on": "body.back", "diameter": 4},
        {"id": "edges", "type": "fillet", "radius": 1}
        | {"edges": [{"kind": "along", "feature": "body", "axis": "z"}]},
    ],
}


class Cancelled(BaseException):
    """The app does not need the result any more.

    Not an Exception, so that a check which catches errors does not swallow it.
    """


class Child:
    def __init__(self, listen: IO[bytes], answer: IO[bytes], functions: dict[str, str]) -> None:
        self._listen_to = listen
        self._answer_to = answer
        self._functions = functions
        self._jobs: queue.SimpleQueue[dict[str, Any]] = queue.SimpleQueue()
        self._cancelled: set[int] = set()
        self._writing = threading.Lock()
        self._parts: OrderedDict[str, Any] = OrderedDict()

    # ---- messages

    def send(self, *messages: dict[str, Any] | bytes) -> None:
        with self._writing:
            for message in messages:
                write_message(self._answer_to, message)

    def _listen(self) -> None:
        while True:
            message = read_message(self._listen_to)
            if not isinstance(message, dict):
                os._exit(0)  # the app is gone
            if "cancel" in message:
                self._cancelled.add(message["cancel"])
            else:
                self._jobs.put(message)

    # ---- life

    def run(self, warm_up: list[str], memory_limit: int) -> None:
        self.send({"pid": os.getpid()})
        threading.Thread(target=self._listen, daemon=True, name="listen").start()
        self._warm_up(warm_up)
        limit_own_memory(memory_limit)
        self.send({"ready": True})
        while True:
            job = self._jobs.get()
            faulthandler.dump_traceback_later(job["seconds"] + LAST_RESORT, exit=True)
            try:
                self._work(job)
            finally:
                faulthandler.cancel_dump_traceback_later()

    def _warm_up(self, names: list[str]) -> None:
        """Load everything slow before the first job. What can't be loaded fails in its job."""
        for name in names:
            try:
                function = self._function(name)
                if name == "describe":
                    from part_whisper.recipe.schema import Recipe

                    function(self._function("build")(Recipe.model_validate(_WARM_UP)))
            except Exception:
                traceback.print_exc()

    def _work(self, job: dict[str, Any]) -> None:
        number = job["id"]
        self.send({"id": number, "begun": True})
        try:
            if number in self._cancelled:
                raise Cancelled
            answer = self._do(job)
        except Cancelled:
            self.send({"id": number, "cancelled": True})
        except MemoryError:
            self.send({"id": number, "failed": "memory"})
            os._exit(3)  # start again with empty memory
        except Exception as error:
            problem = getattr(error, "problem", None)
            if problem is None:
                traceback.print_exc()
                self.send({"id": number, "failed": "error"})
            else:
                self.send({"id": number, "problem": problem.model_dump(mode="json")})
        else:
            self.send({"id": number, "result": True}, answer)
        finally:
            self._cancelled.discard(number)

    # ---- jobs

    def _function(self, name: str) -> Callable[..., Any]:
        """A function by its name. The names come from the app, never from a recipe."""
        module, _, function = self._functions[name].partition(":")
        return getattr(import_module(module), function)

    def _do(self, job: dict[str, Any]) -> bytes:
        from part_whisper.contracts import CheckSettings, PrintResult
        from part_whisper.recipe.schema import Recipe

        recipe = Recipe.model_validate_json(job["recipe"])
        match job["do"]:
            case "build":
                start = time.perf_counter()
                result = self._function("describe")(self._part(recipe))
                result.build_seconds = round(time.perf_counter() - start, 4)
            case "export":
                known = job.get("printing")
                printing = PrintResult.model_validate_json(known) if known else None
                return self._function("export")(self._part(recipe), job["kind"], printing)
            case "checks":
                settings = CheckSettings.model_validate_json(job["settings"])
                part = self._part(recipe)
                result = self._function("checks")(part, settings, self._progress(job["id"]))
            case "lighter":
                settings = CheckSettings.model_validate_json(job["settings"])
                result = self._function("lighter")(
                    recipe, settings, self._part, self._progress(job["id"])
                )
            case other:
                raise ValueError(f"unknown job {other}")
        return result.model_dump_json().encode()

    def _part(self, recipe: Any) -> Any:
        """Build a part, or take it from the last few ones."""
        from part_whisper.contracts import recipe_hash

        mark = recipe_hash(recipe)
        part = self._parts.get(mark)
        if part is None:
            part = self._function("build")(recipe)
            self._parts[mark] = part
            while len(self._parts) > KEEP_PARTS:
                self._parts.popitem(last=False)
        else:
            self._parts.move_to_end(mark)
        # Names and texts do not change the hash, but the files carry them.
        return replace(part, recipe=recipe)

    def _progress(self, number: int) -> Callable[[float, str], None]:
        last = [-math.inf, ""]

        def progress(share: float, text: str) -> None:
            if number in self._cancelled:
                raise Cancelled
            now = time.monotonic()
            if text == last[1] and now - float(last[0]) < PROGRESS_EVERY:
                return
            last[:] = [now, text]
            share = min(max(float(share), 0.0), 1.0) if math.isfinite(share) else 0.0
            self.send({"id": number, "progress": share, "text": str(text)[:300]})

        return progress


def main() -> None:
    faulthandler.enable()
    options = json.loads(sys.argv[1])
    # The CAD libraries print to the standard output. Messages get a channel of their own.
    answer = os.fdopen(os.dup(sys.stdout.fileno()), "wb")
    os.dup2(sys.stderr.fileno(), sys.stdout.fileno())
    listen = os.fdopen(os.dup(sys.stdin.fileno()), "rb")
    os.dup2(os.open(os.devnull, os.O_RDONLY), sys.stdin.fileno())
    if options["background"]:
        lower_own_priority()
    Child(listen, answer, options["functions"]).run(options["warm_up"], options["memory"])


if __name__ == "__main__":
    main()
