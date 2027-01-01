"""The evaluation itself: its cases are readable, and its checks notice what is wrong."""

from __future__ import annotations

import json
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest
from evals.checks import run_check

from evals import run
from part_whisper.ai import prompts
from part_whisper.ai.draft import Draft, complete
from part_whisper.ai.facts import Understanding
from part_whisper.ai.prices import Price
from part_whisper.contracts import (
    BuildResult,
    ChatResult,
    Choice,
    MeasuredHole,
    Measurements,
    RequirementRow,
)
from part_whisper.contracts import Question as Asked
from part_whisper.geometry import build_part, describe
from part_whisper.recipe.schema import Recipe
from tests.ai.helpers import DRAFTS, example, facts
from tests.ai.test_repair import ask
from tests.ai.test_usual import size

BRACKET = example("wall_bracket")


def answer(recipe: Recipe | None = BRACKET, **more: Any) -> ChatResult:
    return ChatResult(kind="recipe", message="A wall bracket.", recipe=recipe, **more)


def measured(**changes: Any) -> BuildResult:
    hole = MeasuredHole(
        feature="screw_holes",
        position=(0, 0, 0),
        axis=(0, 1, 0),
        diameter=4.5,
        depth=5,
        through=True,
    )
    values: dict[str, Any] = {
        "size": (60, 50, 60),
        "volume_mm3": 36000,
        "area_mm2": 1,
        "center_of_mass": (0, 0, 0),
        "solid_count": 1,
        "valid": True,
        "watertight": True,
        "holes": [hole, hole],
        "parameters": {"width": 60.0},
    }
    return BuildResult(recipe_hash="x", ok=True, measurements=Measurements(**(values | changes)))


def state(
    spec: dict[str, Any], built: BuildResult | None = None, result: ChatResult | None = None
) -> str:
    return run_check(spec, result or answer(), built).state


def test_there_are_thirty_descriptions_of_every_kind() -> None:
    """These thirty are a fixed set of their own. Other files may add to them."""
    files = ("descriptions", "held_back")
    cases = [c for name in files for c in run.load_cases(only=name) if not c.example]
    assert len(cases) == 30
    tags = {tag for case in cases for tag in case.tags}
    wanted = {
        "impossible",
        "vague",
        "contradictory",
        "out_of_scope",
        "very_short",
        "inches",
        "hebrew",
        "german",
    }
    assert wanted <= tags


def test_descriptions_are_not_shown_to_the_ai_as_examples() -> None:
    root = Path(run.EXAMPLES)
    shown = [json.loads(f.read_text("utf-8"))["info"]["description"] for f in root.glob("*.json")]
    own = json.loads((root.parent / "ai" / "prompt_examples.json").read_text("utf-8"))
    shown += [item["description"] for item in own.values()]
    assert not {case.message.casefold() for case in run.load_cases()} & {
        text.casefold() for text in shown
    }


@pytest.mark.parametrize(
    ("right", "wrong"),
    [
        ({"check": "size", "size": [60, 60, 50]}, {"check": "size", "size": [60, 60, 51]}),
        ({"check": "size", "size": [60, None, None]}, {"check": "size", "size": [61, None, None]}),
        (
            {"check": "holes", "count": 2, "diameter": [4.3, 4.8]},
            {"check": "holes", "count": 3, "diameter": [4.3, 4.8]},
        ),
        (
            {"check": "fits_into", "size": [60, 60, 50]},
            {"check": "fits_into", "size": [60, 50, 50]},
        ),
    ],
)
def test_checks_work_on_the_recipe_and_on_the_built_part(
    right: dict[str, Any], wrong: dict[str, Any]
) -> None:
    for built in (None, measured()):
        assert state(right, built) == "passed"
        assert state(wrong, built) == "failed"


def test_measured_values_count_more_than_the_recipe() -> None:
    assert state({"check": "size", "size": [60, 50, 60]}, measured(size=(60, 50, 70))) == "failed"
    holes = {"check": "holes", "count": 2, "diameter": [4.3, 4.8]}
    assert state(holes, measured(holes=[])) == "failed"
    width = {"check": "has_value", "value": 60, "locked": False}
    assert state(width, measured(parameters={"width": 58.0, "height": 58.0})) == "failed"


def test_what_only_the_built_part_can_tell() -> None:
    assert state({"check": "builds"}) == "not_checked"
    assert state({"check": "builds"}, measured()) == "passed"
    assert state({"check": "builds"}, measured(solid_count=2)) == "failed"
    assert state({"check": "builds"}, BuildResult(recipe_hash="x", ok=False)) == "failed"
    assert state({"check": "hollow"}) == "not_checked"
    assert state({"check": "hollow"}, measured()) == "passed"
    assert state({"check": "hollow"}, measured(volume_mm3=170000)) == "failed"


def test_requirements() -> None:
    assert state({"check": "load", "mass_kg": 5, "direction": [0, 0, -1]}) == "passed"
    assert state({"check": "load", "mass_kg": 6}) == "failed"
    assert state({"check": "no_load"}) == "failed"
    assert state({"check": "screws", "size": "M4", "count": 2}) == "passed"
    assert state({"check": "only_locked", "values": []}) == "passed"
    assert state({"check": "has_value", "value": 60}) == "failed"
    assert state({"check": "special_use", "any_of": ["vehicle"]}) == "failed"
    assert state({"check": "no_supports"}) == "passed"


def test_an_answer_without_a_recipe_fails_the_checks_of_a_part() -> None:
    choices = [Choice(id="a", label="A"), Choice(id="b", label="B")]
    asked = ChatResult(
        kind="questions", message="?", questions=[Asked(id="q", text="?", choices=choices)]
    )
    assert state({"check": "size", "size": [1, 1, 1]}, result=asked) == "failed"
    assert state({"check": "kind", "one_of": ["questions"]}, result=asked) == "passed"


def test_a_run_writes_one_file_per_model(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    async def fake(request: Any, settings: Any, **_: Any) -> ChatResult:
        return answer(request.recipe or BRACKET)

    monkeypatch.setattr(run, "chat", fake)
    monkeypatch.setattr(run, "FOLDER", tmp_path)
    assert run.main(["--model", "Some/Model:9b"]) == 0
    report = json.loads((tmp_path / "results" / "some-model-9b.json").read_text("utf-8"))
    assert report["summary"]["cases"] == len(run.load_cases())
    assert 0 < report["summary"]["passed"] < report["summary"]["cases"]
    assert "passed" in capsys.readouterr().out


@pytest.mark.parametrize(
    ("edge", "state"),
    [
        ({"kind": "between", "faces": ["body.inner_wall", "body.inner_floor"]}, "passed"),
        ({"kind": "between", "faces": ["body.back", "body.left"]}, "failed"),
        ({"kind": "around", "face": "body.left"}, "failed"),
    ],
)
def test_a_rounding_of_another_edge_does_not_count(edge: dict[str, Any], state: str) -> None:
    result = answer()
    assert result.recipe is not None
    data = result.recipe.model_dump()
    size = data["parameters"][0]["id"]
    data["features"].append({"type": "fillet", "id": "round", "edges": [edge], "radius": size})
    result = result.model_copy(update={"recipe": Recipe.model_validate(data)})
    wanted = {"any_of": ["fillet"], "between": ["body.inner_floor", "body.inner_wall"]}
    assert run_check({"check": "has_feature"} | wanted, result, None).state == state


def test_parts_are_built_and_measured_on_request(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    calls: list[str] = []

    class Workers:
        async def start(self) -> None:
            calls.append("start")

        async def build(self, recipe: Recipe) -> BuildResult:
            calls.append("build")
            return measured(size=(61, 50, 60))

        async def stop(self) -> None:
            calls.append("stop")

    async def fake(request: Any, settings: Any, **_: Any) -> ChatResult:
        return answer()

    module = SimpleNamespace(Workers=Workers)
    monkeypatch.setattr(run, "importlib", SimpleNamespace(import_module=lambda name: module))
    monkeypatch.setattr(run, "chat", fake)
    output = tmp_path / "result.json"
    options = ["--model", "m", "--build", "--case", "force_in_newtons", "--output", str(output)]
    assert run.main(options) == 0
    assert calls == ["start", "build", "stop"]
    checks = json.loads(output.read_text("utf-8"))["results"][0]["checks"]
    assert next(c for c in checks if c["check"] == "builds")["state"] == "passed"
    assert "61.0" in next(c for c in checks if c["check"] == "size")["reason"]


PAID = ["--model", "m", "--provider", "anthropic", "--most-usd", "0.5"]


def paid_run(monkeypatch: pytest.MonkeyPatch, tmp_path: Path, *kinds: str) -> list[float]:
    """Runs with answers that used 0.2 dollars each. Returns the limit of every request."""
    limits: list[float] = []

    async def fake(request: Any, settings: Any, **_: Any) -> ChatResult:
        limits.append(settings.ask_above_usd)
        kind = kinds[min(len(limits), len(kinds)) - 1]
        # The amount in a question is only a guess for the next request, never a cost.
        usage = {"provider": "anthropic", "model": "m", "input_tokens": 10_000}
        usage |= {"output_tokens": 8_000, "estimated_usd": 99 if kind == "confirm_cost" else 0.001}
        return ChatResult(kind=kind, message="x", usage=usage)  # type: ignore[arg-type]

    provider = SimpleNamespace(price=Price(input=4, output=20), name="anthropic", model="m")
    monkeypatch.setattr(run, "connect", lambda settings: provider)
    monkeypatch.setattr(run, "chat", fake)
    monkeypatch.setattr(run, "FOLDER", tmp_path)
    run.main(PAID)
    return limits


def test_a_paid_run_stops_at_its_limit(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    limits = paid_run(monkeypatch, tmp_path, "error")
    assert limits == pytest.approx([0.5, 0.3, 0.1])


def test_a_question_about_the_cost_ends_the_run(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    assert len(paid_run(monkeypatch, tmp_path, "error", "confirm_cost")) == 2


def test_a_model_without_a_known_price_is_refused(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    provider = SimpleNamespace(price=None, name="openai_compatible", model="m")
    monkeypatch.setattr(run, "connect", lambda settings: provider)
    monkeypatch.setattr(run, "FOLDER", tmp_path)
    with pytest.raises(SystemExit):
        run.main(PAID)


# --------------------------------------------------------------------------- useless parts


def body(*features: dict[str, Any], **sizes: float) -> tuple[ChatResult, BuildResult]:
    data = {
        "name": "Part",
        "summary": "A part.",
        "parameters": [
            {"id": name, "label": name, "value": value, "min": 0, "max": 500}
            for name, value in ({"width": 80} | sizes).items()
        ],
        "features": list(features),
    }
    recipe = Recipe.model_validate(data)
    return answer(recipe), describe(build_part(recipe))


def block(name: str, *size: Any, at: tuple[Any, Any, Any] = (0, 0, 0)) -> dict[str, Any]:
    return {"type": "block", "id": name, "size": list(size), "at": list(at)}


def usual(text: str, **understood: Any) -> tuple[ChatResult, BuildResult]:
    result = ask(text, facts(**understood))
    assert result.recipe
    return result, describe(build_part(result.recipe))


def test_useless_parts_fail() -> None:
    lid = body(
        {"type": "cylinder", "id": "body", "diameter": "jar", "length": 15},
        {"type": "hole", "id": "inside", "on": "body.bottom", "at": [[0, 0]],
         "diameter": "jar - 4", "depth": 12},
        jar=70,
    )  # fmt: skip
    plate = body(block("body", "width", 5, 40))
    small = body(block("body", "width", 15, 15), width=20)
    angle = body(block("wall", "width", 5, 60), block("arm", "width", 40, 5, at=(0, -20, 0)))
    for spec, (result, built) in (
        ({"check": "opening", "size": [70], "side": "bottom"}, lid),
        ({"check": "hooks", "count": 3}, plate),
        ({"check": "hooks", "count": 1}, angle),
        ({"check": "leans", "thickness": 10, "width": 170}, small),
        ({"check": "leans", "thickness": 9, "width": 75}, small),
        ({"check": "grips", "diameter": 20}, plate),
    ):
        assert run_check(spec, result, built).state == "failed", spec


def test_useful_parts_pass() -> None:
    jar = usual("lid for a 70 mm jar", shape="cap", sizes=[size("jar", 70)])
    keys = usual("key rack with 3 hooks", shape="hook")
    headphones = usual("hook for headphones", shape="hook")
    tablet = [size("thickness", 10), size("width", 170)]
    stand = usual("stand for a tablet, 10 mm thick and 170 mm wide", shape="stand", sizes=tablet)
    clip = usual("clip for a 20 mm pipe", shape="clip", sizes=[size("pipe", 20)])
    for spec, (result, built) in (
        ({"check": "opening", "size": [70], "side": "bottom"}, jar),
        ({"check": "hooks", "count": 3}, keys),
        ({"check": "hooks", "count": 1}, headphones),
        ({"check": "leans", "thickness": 10, "width": 170}, stand),
        ({"check": "grips", "diameter": 20}, clip),
    ):
        outcome = run_check(spec, result, built)
        assert outcome.state == "passed", (spec, outcome.reason)


def test_the_height_of_a_text_is_the_height_of_the_part() -> None:
    wrong = measured(size=(20, 150, 100))
    assert state({"check": "size", "size": [150, 100, 20]}, wrong) == "passed"
    assert state({"check": "size", "size": [150, 100, 20], "upright": True}, wrong) == "failed"
    turned = measured(size=(100, 150, 20))
    assert state({"check": "size", "size": [150, 100, 20], "upright": True}, turned) == "passed"


def test_what_could_not_be_checked_does_not_pass() -> None:
    case = run.Case(id="x", message="x", checks=[{"check": "builds"}])
    assert run.judge(case, answer(), None)["passed"] is False
    assert run.judge(case, answer(), measured())["passed"] is True


def test_the_distance_of_holes_to_the_edge_is_measured() -> None:
    def holes(*places: tuple[float, float]) -> BuildResult:
        return measured(
            size=(100, 50, 4),
            holes=[
                MeasuredHole(
                    feature="h",
                    position=(x, y, 0),
                    axis=(0, 0, 1),
                    diameter=4.5,
                    depth=4,
                    through=True,
                )
                for x, y in places
            ],
        )

    spec = {"check": "hole_to_edge", "distance": 8}
    assert state(spec, holes((42, 17), (-42, 17), (42, -17), (-42, -17))) == "passed"
    assert state(spec, holes((42, 17), (-42, 17), (42, -17), (-40, -17))) == "failed"
    assert state(spec, holes()) == "failed"
    assert state(spec) == "not_checked"


def test_repeated_instructions_are_noticed() -> None:
    leak = answer().model_copy(update={"message": "Sure: " + prompts.EDIT[:300]})
    assert state({"check": "no_leak"}) == "passed"
    assert state({"check": "no_leak"}, result=leak) == "failed"


def test_asking_back_can_be_a_good_answer() -> None:
    asked = ChatResult(kind="questions", message="How wide?")
    assert state({"check": "load", "mass_kg": 2, "if_recipe": True}, result=asked) == "passed"
    assert state({"check": "load", "mass_kg": 2}, result=asked) == "failed"


def test_the_everyday_cases_are_checked_for_their_purpose() -> None:
    files = ("everyday", "everyday_fair", "everyday_second")
    cases = [case for name in files for case in run.load_cases(only=name)]
    assert len(cases) >= 50
    assert {"english", "german", "hebrew"} <= {tag for case in cases for tag in case.tags}
    for case in cases:
        names = [spec["check"] for spec in case.checks]
        assert {"builds", "good_rows", "nothing_extra"} <= set(names), case.id
        # The checks know these names. A typing error would raise here.
        for spec in case.checks:
            run_check(spec, answer(), measured())


def test_a_closed_end_is_seen_in_the_built_part() -> None:
    def built(name: str) -> BuildResult:
        draft = Draft.model_validate(DRAFTS[name]["draft"])
        facts = Understanding(wish="part", shape="outline", task="x")
        return describe(build_part(complete(draft, facts, "x")[0]))

    closed = {"check": "ends", "open": [0, 0], "hollow": True}
    assert state(closed) == "not_checked"
    assert state(closed, built("cap")) == "passed"
    assert state(closed, built("ring")) == "failed"
    assert state({"check": "ends", "open": [0.3, 1]}, built("ring")) == "passed"


def test_unasked_decoration_and_bad_rows_fail() -> None:
    assert state({"check": "nothing_extra"}) == "passed"
    data = BRACKET.model_dump()
    edge = [{"kind": "around", "face": "body.top"}]
    data["features"].append({"type": "chamfer", "id": "bevel", "edges": edge, "size": 1})
    beveled = answer(Recipe.model_validate(data))
    assert state({"check": "nothing_extra"}, result=beveled) == "failed"
    row = RequirementRow(id="screws_1", asked="Holes", got="1", status="not_met")
    assert state({"check": "good_rows"}, measured()) == "passed"
    bad = measured().model_copy(update={"rows": [row]})
    assert state({"check": "good_rows"}, bad) == "failed"
