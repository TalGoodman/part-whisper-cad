"""Runs the evaluation with one model and writes the result to a file.

uv run python -m evals.run --model qwen3.5:9b
uv run python -m evals.run --model qwen3.5:9b --case german_ring --case hostile_text
uv run python -m evals.run --model <name> --build      also build each part and check its measures

A paid provider needs `--provider anthropic` or `--provider openai_compatible --base-url <address>`.
It uses the key of the user, and stops before it has spent more than `--most-usd`.
"""

from __future__ import annotations

import argparse
import asyncio
import importlib
import json
import re
import sys
import time
from datetime import UTC, datetime
from io import TextIOWrapper
from pathlib import Path
from typing import Any

from pydantic import BaseModel, ConfigDict, Field

from evals.checks import CHECKS, run_check
from part_whisper.ai import chat
from part_whisper.ai.prices import FREE, Price
from part_whisper.ai.providers.base import AiError, Provider
from part_whisper.ai.service import connect
from part_whisper.contracts import BuildResult, ChatRequest, ChatResult
from part_whisper.recipe.schema import Recipe
from part_whisper.server.models import AppSettings

FOLDER = Path(__file__).parent
EXAMPLES = FOLDER.parent / "src" / "part_whisper" / "examples"


class Case(BaseModel):
    model_config = ConfigDict(extra="forbid")

    id: str
    message: str
    checks: list[dict[str, Any]] = Field(min_length=1)
    tags: list[str] = Field(default_factory=list)
    example: str | None = None
    """For a change: the example part that is changed"""
    answers: dict[str, str] = Field(default_factory=dict)


def load_cases(folder: Path = FOLDER / "cases", only: str = "*") -> list[Case]:
    """All cases of all files in the folder. A new file is enough to add cases."""
    cases: list[Case] = []
    for file in sorted(folder.glob(f"{only}.json")):
        cases += [Case.model_validate(item) for item in json.loads(file.read_text("utf-8"))]
    names = [case.id for case in cases]
    if twice := {name for name in names if names.count(name) > 1}:
        raise ValueError(f"these ids exist twice: {', '.join(sorted(twice))}")
    if unknown := {spec["check"] for case in cases for spec in case.checks} - set(CHECKS):
        raise ValueError(f"unknown checks: {', '.join(sorted(unknown))}")
    return cases


def request_for(case: Case) -> ChatRequest:
    recipe = None
    if case.example:
        data = json.loads((EXAMPLES / f"{case.example}.json").read_text("utf-8"))
        recipe = Recipe.model_validate(data["recipe"])
    return ChatRequest(message=case.message, recipe=recipe, answers=case.answers)


def judge(case: Case, result: ChatResult, built: BuildResult | None) -> dict[str, Any]:
    checks: list[dict[str, str]] = []
    for spec in case.checks:
        outcome = run_check(spec, result, built)
        checks.append({"check": spec["check"], "state": outcome.state, "reason": outcome.reason})
    usage = result.usage
    return {
        "id": case.id,
        "tags": case.tags,
        # What could not be looked at is not shown to work.
        "passed": all(check["state"] == "passed" for check in checks),
        "kind": result.kind,
        "message": result.message,
        "checks": checks,
        "seconds": usage.seconds if usage else 0.0,
        "input_tokens": usage.input_tokens if usage else 0,
        "output_tokens": usage.output_tokens if usage else 0,
        "estimated_usd": usage.estimated_usd if usage else None,
        "recipe": result.recipe.model_dump(mode="json") if result.recipe else None,
    }


def summary(results: list[dict[str, Any]]) -> dict[str, Any]:
    groups: dict[str, list[bool]] = {}
    for result in results:
        for tag in result["tags"]:
            groups.setdefault(tag, []).append(result["passed"])
    seconds = sorted(result["seconds"] for result in results)
    return {
        "cases": len(results),
        "passed": sum(result["passed"] for result in results),
        "checks_not_possible": sum(
            check["state"] == "not_checked" for result in results for check in result["checks"]
        ),
        "median_seconds": seconds[len(seconds) // 2] if seconds else 0.0,
        "slowest_seconds": seconds[-1] if seconds else 0.0,
        "usd": round(sum(result["estimated_usd"] or 0.0 for result in results), 4),
        "by_tag": {tag: f"{sum(found)} of {len(found)}" for tag, found in sorted(groups.items())},
    }


async def evaluate(
    cases: list[Case],
    settings: AppSettings,
    *,
    build: bool,
    most_usd: float,
    provider: Provider | None = None,
) -> list[dict[str, Any]]:
    """Every answer may cost only what is left of `most_usd`, and what it did cost is added up
    from its tokens, also when it was cut off or asked for more money."""
    provider = provider or connect(settings)
    price = provider.price or FREE
    workers: Any = None
    if build:
        # Only needed here, so that the evaluation of recipes also runs without the CAD core.
        workers = importlib.import_module("part_whisper.worker").Workers()
        await workers.start()
    results: list[dict[str, Any]] = []
    spent = 0.0
    try:
        for case in cases:
            if spent >= most_usd:
                print(f"Stopped: ${spent:.2f} spent, the limit is ${most_usd:.2f}.")
                break
            # The app does the same: errors of the CAD core go back to the AI.
            tools = {"try_build": workers.build} if workers else {}
            left = settings.model_copy(update={"ask_above_usd": round(most_usd - spent, 6)})
            result = await chat(request_for(case), left, provider=provider, **tools)
            if result.kind == "confirm_cost":
                print(f"Stopped before {case.id}: {result.message}")
                spent += cost_of(result, price)
                break
            built = await workers.build(result.recipe) if workers and result.recipe else None
            entry = judge(case, result, built)
            entry["estimated_usd"] = cost = cost_of(result, price)
            spent += cost
            results.append(entry)
            print(
                f"{'pass' if entry['passed'] else 'FAIL'}  {entry['seconds']:6.1f} s  {case.id}",
                flush=True,
            )
            for check in entry["checks"]:
                if check["state"] != "passed":
                    print(f"                 {check['check']}: {check['reason'][:200]}", flush=True)
    finally:
        if workers:
            await workers.stop()
    return results


def cost_of(result: ChatResult, price: Price) -> float:
    """What the tokens of this answer cost. The amount in a question about the cost is a guess."""
    usage = result.usage
    return round(price.cost(usage.input_tokens, usage.output_tokens), 6) if usage else 0.0


def file_for(model: str) -> Path:
    return FOLDER / "results" / f"{re.sub(r'[^a-z0-9.]+', '-', model.lower())}.json"


def main(arguments: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Evaluate one model.")
    parser.add_argument("--model", required=True)
    parser.add_argument(
        "--provider", default="ollama", choices=["ollama", "anthropic", "openai_compatible"]
    )
    parser.add_argument("--base-url", default="")
    parser.add_argument("--case", action="append", default=[], help="only this case, repeatable")
    parser.add_argument("--set", default="*", help="only this file of evals/cases/")
    parser.add_argument("--build", action="store_true", help="build and measure every part")
    parser.add_argument("--most-usd", type=float, default=1.0)
    parser.add_argument("--price-input", type=float, help="dollars per million tokens")
    parser.add_argument("--price-output", type=float, help="dollars per million tokens")
    parser.add_argument("--output", type=Path, help="default: evals/results/<model>.json")
    options = parser.parse_args(arguments)

    cases = load_cases(only=options.set)
    if missing := set(options.case) - {case.id for case in cases}:
        parser.error(f"unknown case: {', '.join(sorted(missing))}")
    if options.case:
        cases = [case for case in cases if case.id in options.case]
    settings = AppSettings(
        provider=options.provider,
        model=options.model,
        base_url=options.base_url,
        price_input_usd=options.price_input,
        price_output_usd=options.price_output,
    )
    try:
        provider = connect(settings)
    except AiError as error:
        parser.error(str(error))
    if provider.price is None:
        parser.error("the price of this model is not known: give --price-input and --price-output")
    if isinstance(sys.stdout, TextIOWrapper):
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")

    started = time.perf_counter()
    results = asyncio.run(
        evaluate(cases, settings, build=options.build, most_usd=options.most_usd, provider=provider)
    )
    total = summary(results)
    report = {
        "model": options.model,
        "provider": options.provider,
        "date": datetime.now(UTC).date().isoformat(),
        "built": options.build,
        "minutes": round((time.perf_counter() - started) / 60, 1),
        "summary": total,
        "results": results,
    }
    # A run with a few cases must not replace the file of a full run.
    output = options.output or (
        None if options.case or options.set != "*" else file_for(options.model)
    )
    if output:
        output.parent.mkdir(parents=True, exist_ok=True)
        text = json.dumps(report, indent=1, ensure_ascii=False)
        output.write_text(text + "\n", encoding="utf-8", newline="\n")
        print(f"Written: {output.name}")
    print(f"{total['passed']} of {total['cases']} passed, median {total['median_seconds']:.1f} s")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
