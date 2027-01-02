"""Plans a part by pieces, builds it, looks at it, and plans again when something is missing.

The AI gets one precise correction. When that leaves something out too, and there is time, it starts
once more from the beginning. The best of these parts is the answer.
"""

from __future__ import annotations

import asyncio
import logging
import time
from collections.abc import Awaitable, Callable, Generator
from contextlib import contextmanager
from dataclasses import dataclass, field
from typing import Any

from part_whisper.ai import prompts
from part_whisper.ai.draft import Draft, DraftProblem
from part_whisper.ai.facts import Understanding
from part_whisper.ai.layout import lay_out
from part_whisper.ai.pieces import Compiled, compile_plan
from part_whisper.ai.plan import Plan
from part_whisper.ai.plan_prompt import plan_schema, plan_system, plan_task
from part_whisper.ai.providers.base import Ask, CutOff, Turn
from part_whisper.ai.sense import Gap, plan_problems, sensible
from part_whisper.ai.standards import standards_in
from part_whisper.ai.wording import plain_name
from part_whisper.contracts import BuildResult
from part_whisper.recipe.schema import Recipe
from part_whisper.worker.workers import WorkerError

log = logging.getLogger(__name__)

TRIES = 3
ENOUGH_TIME = 32.0
"""Seconds after which no new plan is started"""
SURE, UNSURE, ROW = 4, 2, 3
"""What a gap costs: one that the user has to hear of, one that may be a mistake of our check, and a
row of the table that is not met"""


@dataclass(slots=True)
class Tried[Part]:
    part: Part
    gaps: list[Gap]
    score: int


@dataclass(slots=True)
class Result[Part]:
    """The best part, or why there is none."""

    best: Tried[Part] | None = None
    problem: DraftProblem = field(default_factory=lambda: DraftProblem(["no answer"]))


def plan_ask(facts: Understanding, text: str, answers: dict[str, str]) -> Ask:
    known = [thing.sentence for thing in standards_in(text)]
    return Ask(
        "design", plan_system(), [Turn("user", plan_task(facts, text, answers, known))],
        plan_schema(),
    )  # fmt: skip


def compiled(plan: Plan, facts: Understanding, text: str) -> tuple[Compiled, list[Gap]]:
    """The draft of a plan and what the plan leaves out. Raises DraftProblem."""
    known = standards_in(text)
    better = sensible(plan, facts, text, known)
    gaps = plan_problems(better, facts, text, known)
    try:
        made = compile_plan(better, text, load=facts.load is not None)
    except DraftProblem as problem:
        raise DraftProblem([*problem.problems, *(gap.for_ai for gap in gaps)][:8]) from None
    return made, gaps + swallowed(made)


def swallowed(made: Compiled) -> list[Gap]:
    """Pieces that disappear inside another one."""
    boxes: dict[str, list[tuple[float, float]]] = {}
    for name, solid in made.solids.items():
        if solid.piece.shape != "rib":
            boxes[name] = [
                (solid.edge(axis, -1).value(made.values), solid.edge(axis, 1).value(made.values))
                for axis in range(3)
            ]
    gaps = []
    for name, box in boxes.items():
        piece = made.solids[name].piece
        for other, around in boxes.items():
            host = made.solids[other].piece
            full = host.shape == "block" and host.inside == "solid"
            if other == name or not full or piece.inside != "solid":
                continue
            if all(a[0] - 1e-3 <= b[0] and b[1] <= a[1] + 1e-3
                   for a, b in zip(around, box, strict=True)):  # fmt: skip
                gaps.append(Gap(f"{name} lies completely inside {other}, so nobody sees it. Give "
                                "it another side or size"))  # fmt: skip
    return gaps


def all_there(made: Compiled, recipe: Recipe, built: BuildResult) -> list[Gap]:
    """A repair may have left something out. Every piece and cut of the plan must be in the recipe,
    and every round hole in the finished solid."""
    if built.measurements is None:
        return []
    gaps = []
    ids = {feature.id for feature in recipe.features}
    for feature in made.draft["features"]:
        if feature["id"] not in ids:
            name = plain_name(feature["id"], "a piece")
            gaps.append(
                Gap(f"{feature['id']} could not be built. Give it another size or place", name)
            )
    gaps += [Gap(problem, "") for problem in lay_out(recipe).problems[:3]]
    for cut in made.plan.cuts:
        if cut.kind not in {"round_hole", "screw_hole"} or cut.hexagonal:
            continue  # a hexagonal hole is no round one, so the measuring does not list it
        wanted = max(cut.count, len(cut.widths))
        found = sum(hole.feature.startswith(cut.id[:28]) for hole in built.measurements.holes)
        if found < wanted:
            name = plain_name(cut.id, "holes")
            gaps.append(
                Gap(f"{cut.id}: only {found} of {wanted} holes are in the finished part. Give them "
                    "more room", f"{wanted} {name} (there are {found})")
            )  # fmt: skip
    return gaps


@contextmanager
def our_slips(others: tuple[type[Exception], ...]) -> Generator[None]:
    """An error in our own rules is a failed try with a plain message, and never an error of the
    program. What the worker or the service reports goes on as it is."""
    try:
        yield
    except (DraftProblem, CutOff, WorkerError, OSError, *others):
        raise
    except Exception as error:
        # No text of the error, because it can hold words of the user.
        log.warning("a plan could not be made: %s", type(error).__name__)
        raise DraftProblem(
            ["this plan could not be built. Plan fewer and simpler pieces, each on an earlier one"]
        ) from None


async def best_by_pieces[Part](
    ask: Ask,
    facts: Understanding,
    text: str,
    send: Callable[[Ask], Awaitable[str]],
    read: Callable[[str], Plan],
    build: Callable[[Draft], Awaitable[Part]],
    look: Callable[[Part], tuple[Recipe, BuildResult | None, list[Gap], int]],
    stops: tuple[type[Exception], ...] = (),
) -> Result[Part]:
    """`send` asks the AI, `build` makes the part, `look` tells what is wrong with it. An error in
    `stops`, such as a cost limit, ends the tries, and a part that is there already is kept."""
    result: Result[Part] = Result()
    started = time.monotonic()
    turns = list(ask.turns)
    for attempt in range(TRIES):
        if attempt and time.monotonic() - started > ENOUGH_TIME:
            break
        answer = "{}"
        try:
            answer = await send(Ask(ask.name, ask.system, turns, ask.schema, attempt))
            with our_slips(stops):
                plan = read(answer)
                made, gaps = await asyncio.to_thread(compiled, plan, facts, text)
                part = await build(Draft.model_validate(made.draft))
                recipe, built, more, rows = look(part)
                if built is not None:
                    more = [*more, *all_there(made, recipe, built)]
            gaps = list({gap.for_ai: gap for gap in [*gaps, *more]}.values())
            score = ROW * rows + sum(SURE if gap.for_user else UNSURE for gap in gaps)
            if result.best is None or score < result.best.score:
                result.best = Tried(part, gaps, score)
            if not gaps and not rows:
                break
            problems = [gap.for_ai for gap in gaps if gap.for_ai]
            if not problems:
                break  # nothing that an AI could do better
        except DraftProblem as problem:
            result.problem = problem
            problems = problem.problems
        except CutOff:
            problems = ["the answer was far too long. Use fewer pieces"]
            result.problem = DraftProblem(problems)
        except stops:
            if result.best is None:
                raise
            break
        turns = _next_turns(ask, answer, problems, attempt)
    return result


def _next_turns(ask: Ask, answer: str, problems: list[str], attempt: int) -> list[Turn]:
    if attempt == 0:
        said: list[Any] = [Turn("assistant", answer or "{}")]
        return [*ask.turns, *said, Turn("user", prompts.correction(problems[:6]))]
    # Small models copy their own last answer, so the last plan starts afresh.
    last = ask.turns[-1]
    return [
        *ask.turns[:-1],
        Turn(last.role, f"{last.text}\n{prompts.fresh_start(problems[:6])}"),
    ]
