"""Stand-ins for the slow functions. They run inside a real worker process.

What they do depends on the name of the recipe: "build crash" ends the process while it builds,
"check crash" while it checks.
"""

from __future__ import annotations

import ctypes
import faulthandler
import math
import os
import sys
import time
from typing import Any

from part_whisper.built_part import BuiltPart
from part_whisper.contracts import (
    BuildResult,
    CheckSettings,
    ChecksResult,
    LighterResult,
    Measurements,
    PrintResult,
    RequirementRow,
    StressResult,
    recipe_hash,
)

MARK = "PW_TEST_"
KEPT: list[bytearray] = []


def misbehave(name: str) -> None:
    if name == "crash":
        os.abort()
    if name == "crash in C":
        crash: Any = faulthandler
        crash._sigsegv()
    if name == "leave":
        os._exit(7)
    if name == "hang":
        while True:
            time.sleep(0.05)
    if name == "hang in C":
        hold_the_interpreter()
    if name == "memory":
        keep = []
        while True:
            keep.append(bytearray(b"x") * (32 << 20))
    if name == "keep":
        KEPT.append(bytearray(b"x") * (800 << 20))
    if name == "error":
        raise RuntimeError("a mistake in the code")
    if name == "noise":
        os.write(1, b"text that a CAD library prints\n" * 50)
        print("more text", flush=True)


def hold_the_interpreter() -> None:
    """Sleeps in C without giving other threads a turn, like a CAD library that hangs."""
    library = "kernel32" if sys.platform == "win32" else None
    wait: Any = ctypes.PyDLL(library)
    if sys.platform == "win32":
        wait.Sleep(600_000)
    else:
        wait.sleep(600)


def build(recipe: Any) -> Any:
    """The real CAD engine, after the mistake that the name asks for."""
    from part_whisper.geometry import build_part

    misbehave(recipe.name.removeprefix("build "))
    return build_part(recipe)


class Box:
    """Stands for a solid, so that a worker starts without the CAD engine."""

    def __init__(self, size: list[float]) -> None:
        self.size = size

    def Volume(self) -> float:
        return math.prod(self.size)


def light_build(recipe: Any) -> Any:
    misbehave(recipe.name.removeprefix("build "))
    box = Box([float(length) for length in recipe.features[0].size])
    return BuiltPart(recipe, recipe_hash(recipe), box, {})


def light_describe(part: Any) -> BuildResult:
    now = Measurements(
        size=part.solid.size,
        volume_mm3=part.solid.Volume(),
        area_mm2=1,
        center_of_mass=(0, 0, 0),
        solid_count=1,
        valid=True,
        watertight=True,
        holes=[],
        parameters={},
    )
    return BuildResult(recipe_hash=part.recipe_hash, ok=True, measurements=now)


def light_export(part: Any, kind: str, printing: PrintResult | None) -> bytes:
    return kind.encode()


def checks(part: Any, settings: CheckSettings, progress: Any) -> ChecksResult:
    name = part.recipe.name.removeprefix("check ")
    progress(0.1, "Starting")
    if name == "keep slow":
        misbehave("keep")
    if name in {"slow", "keep slow"}:
        for step in range(600):
            progress(step / 600, f"Step {step}")
            time.sleep(0.05)
    misbehave(name)
    progress(1.5, "Done")
    return ChecksResult(
        recipe_hash=part.recipe_hash,
        stress=StressResult(
            recipe_hash=part.recipe_hash,
            verdict="could_not_check",
            headline="A test",
            reason=f"{settings.safety_factor_plastic:g}",
            material=part.recipe.requirements.material,
        ),
        printing=PrintResult(recipe_hash=part.recipe_hash, status="ok", headline="A test"),
        rows=[
            RequirementRow(id="volume", asked="", got=f"{part.solid.Volume():.0f}", status="met"),
            RequirementRow(id="pid", asked="", got=str(os.getpid()), status="met"),
            RequirementRow(
                id="keys",
                asked="",
                got=",".join(sorted(key for key in os.environ if key.startswith(MARK))),
                status="met",
            ),
        ],
    )


def lighter(recipe: Any, settings: CheckSettings, build: Any, progress: Any) -> LighterResult:
    progress(0.5, "Searching")
    misbehave(recipe.name.removeprefix("check "))
    return LighterResult(
        found=True,
        recipe=recipe,
        before_g=build(recipe).solid.Volume(),
        tried=1,
        passed=1,
        explanation="A test",
    )
