"""The whole check: verdicts, wording, and what happens when something can't be checked."""

from __future__ import annotations

import base64
import re
import time
from types import ModuleType
from typing import Any

import cadquery as cq
import numpy as np
import pytest

from part_whisper.checks import fem, run_checks, stress, weight_g, words
from part_whisper.checks.materials import MATERIALS
from part_whisper.checks.stress import verdict_for
from part_whisper.contracts import CheckSettings, ChecksResult, PrinterSettings
from part_whisper.recipe.schema import LoadRequirement, Recipe, SpecialUse
from tests.checks.parts import (
    BuiltPart,
    block,
    block_faces,
    bracket,
    built,
    change,
    example_recipe,
    reference_solid,
    simple_recipe,
)

BANNED = re.compile(r"\b(safe|safely|safest|certif\w*|guarant\w*|warrant\w*)\b", re.IGNORECASE)
SIZE = (60.0, 20.0, 10.0)
LOAD: dict[str, Any] = {"force_n": 20, "area": "whole_face", "constant": False}


def check(part: BuiltPart, **settings: Any) -> ChecksResult:
    return run_checks(part, CheckSettings(**settings), lambda share, text: None)


def small(load: dict[str, Any] | None = LOAD, **requirements: Any) -> BuiltPart:
    """A short beam, which is calculated in a second."""
    recipe = simple_recipe("Beam", SIZE, load=load, **requirements)
    return built(recipe, block(SIZE).val(), block_faces(SIZE))


def texts(value: Any) -> list[str]:
    """Every text in a result, without the packed arrays."""
    if isinstance(value, str):
        return [value] if len(value) < 2000 else []
    if isinstance(value, dict):
        return [text for name, item in value.items() if name != "field" for text in texts(item)]
    if isinstance(value, list | tuple):
        return [text for item in value for text in texts(item)]
    return []


# --------------------------------------------------------------------------- verdicts


def test_limits_of_the_verdicts() -> None:
    """Full factor, two thirds of it, and below. Decided by the owner."""
    for required in (3.0, 2.0, 5.0):
        assert verdict_for(required, required) == "looks_ok"
        assert verdict_for(required * 0.999, required) == "borderline"
        assert verdict_for(required * 2 / 3, required) == "borderline"
        assert verdict_for(required * 0.666, required) == "likely_too_weak"


def test_headlines_are_exactly_as_decided() -> None:
    assert words.HEADLINES["looks_ok"] == "Looks OK"
    assert words.HEADLINES["borderline"] == "Borderline"
    assert words.HEADLINES["likely_too_weak"] == "Likely too weak"
    assert words.HEADLINES["could_not_check"] == "Could not check"


@pytest.mark.parametrize(
    ("force", "verdict", "row"),
    [
        (50, "looks_ok", "met"),
        (90, "borderline", "warning"),
        (400, "likely_too_weak", "not_met"),
    ],
)
def test_each_verdict(force: float, verdict: str, row: str) -> None:
    """The beam formula gives 9 MPa for 50 N, and PLA has 39 MPa: a factor of 4.3."""
    result = check(small(LOAD | {"force_n": force}))
    assert result.stress.verdict == verdict
    assert result.stress.safety_factor == pytest.approx(39 / (9 * force / 50), rel=0.12)
    assert result.stress.required_factor == 3
    assert [(r.id, r.status) for r in result.rows] == [("load", row)]
    # The verdict holds for one print direction only, and both places say so.
    for text in (result.stress.reason or "", result.rows[0].got):
        assert "when it is printed standing as drawn" in text or "lying on its" in text


def test_metal_needs_half_the_reserve_and_is_not_printed() -> None:
    result = check(small(LOAD | {"force_n": 500}, material="S235", no_supports=True))
    assert result.stress.required_factor == 2
    assert result.stress.print_direction is None
    assert result.stress.verdict == "looks_ok"
    assert result.printing.status == "not_printed"
    assert [r.id for r in result.rows] == ["load"]


def test_the_wanted_factor_can_be_changed() -> None:
    result = check(small(LOAD | {"force_n": 50}), safety_factor_plastic=6)
    assert result.stress.required_factor == 6
    assert result.stress.verdict == "borderline"


def test_layers_make_an_upright_print_weaker() -> None:
    """Bending pulls at the layers when the beam is printed standing on its end."""
    found = {d.id: d.strength_factor for d in check(small()).printing.directions}
    assert found["x+"] == found["x-"]
    flat, upright = found["z+"], found["x+"]
    assert flat is not None
    assert upright is not None
    assert upright < 0.55 * flat  # 17 MPa between the layers, 39 MPa along them


def test_x_kilograms_pull_with_9_81_newtons_each() -> None:
    result = check(small({"mass_kg": 2, "area": "whole_face"}))
    assert result.stress.load_n == pytest.approx(19.62)


def test_the_outer_third_is_worse_than_an_even_load() -> None:
    """The load pulls at the top. Its outer third is centred at 5/6 of the length."""
    recipe = simple_recipe("Shelf", SIZE, load=LOAD | {"area": "outer_third"})
    recipe.faces.load = ["body.top"]
    even = recipe.model_copy(deep=True)
    assert even.requirements.load is not None
    even.requirements.load.area = "whole_face"
    solid = block(SIZE).val()
    outer, whole = (check(built(r, solid, block_faces(SIZE))).stress for r in (recipe, even))
    assert outer.judged_stress is not None
    assert whole.judged_stress is not None
    assert outer.judged_stress == pytest.approx(20 * 50 * 6 / (20 * 100), rel=0.12)
    assert outer.judged_stress == pytest.approx(5 / 3 * whole.judged_stress, rel=0.05)


# ---------------------------------------------------------------------------- mesh sizes


def test_meshes_that_disagree_give_uncertain(monkeypatch: pytest.MonkeyPatch) -> None:
    """After a third calculation that still differs, the less favourable one is shown."""
    monkeypatch.setattr(stress, "MESH_AGREEMENT", 0.0)
    monkeypatch.setattr("part_whisper.checks.run.MESH_AGREEMENT", 0.0)
    result = check(small(LOAD | {"force_n": 50}))
    assert result.stress.uncertain
    assert len(result.stress.mesh_elements) == 3
    assert result.stress.mesh_elements == sorted(result.stress.mesh_elements)
    assert any(text.startswith("Uncertain") for text in result.stress.warnings)
    row = result.rows[0]
    assert row.status == "warning"
    assert "uncertain" in row.got


def test_two_meshes_are_enough_when_they_agree() -> None:
    result = check(small())
    assert not result.stress.uncertain
    assert len(result.stress.mesh_elements) == 2
    assert result.stress.mesh_difference is not None
    assert result.stress.mesh_difference < 0.10


# ------------------------------------------------------------------------------ honesty


@pytest.mark.parametrize(
    "use", ["holds_people", "vehicle", "climbing", "pressure", "lifting", "medical"]
)
def test_special_uses_are_not_rated(use: SpecialUse) -> None:
    result = check(small(special_use=use))
    stress = result.stress
    assert stress.verdict == "not_rated"
    assert stress.headline == "Not rated"
    assert "does not rate" in (stress.reason or "")
    assert (stress.safety_factor, stress.field, stress.mesh_elements) == (None, None, [])
    assert result.rows[0].status == "could_not_check"
    # The model can still be made, so the print check runs.
    assert result.printing.status == "ok"


def test_without_a_load_nothing_is_rated() -> None:
    result = check(small(None))
    assert result.stress.verdict == "could_not_check"
    assert result.stress.headline == "Could not check"
    assert "No load" in (result.stress.reason or "")
    assert result.rows == []


def test_missing_faces_give_a_reason() -> None:
    for name, text in (("body.left", "held"), ("body.right", "pulls")):
        part = small()
        part.named_faces[name] = []
        result = check(part)
        assert result.stress.verdict == "could_not_check"
        assert text in (result.stress.reason or "")
    part = small()
    part.recipe.faces.fixed = []
    assert "not known where" in (check(part).stress.reason or "")


def test_a_failed_calculation_gives_a_reason_without_details(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    def broken(*_: Any, **__: Any) -> None:
        raise RuntimeError("C:/secret/folder/file.py line 3")

    monkeypatch.setattr(fem, "solve", broken)
    result = check(small())
    assert result.stress.verdict == "could_not_check"
    assert result.stress.headline == "Could not check"
    assert result.stress.safety_factor is None
    assert result.rows[0].status == "could_not_check"
    assert not any("secret" in text for text in texts(result.model_dump()))
    # The print check does not depend on it.
    assert result.printing.status == "ok"


def test_a_failed_print_check_uses_the_weakest_direction(
    geometry: ModuleType, monkeypatch: pytest.MonkeyPatch
) -> None:
    flat = check(small()).stress.safety_factor

    def broken(_: Any) -> None:
        raise ValueError

    monkeypatch.setattr(geometry, "triangulate", broken)
    result = check(small(no_supports=True))
    assert result.printing.status == "could_not_check"
    assert result.stress.print_direction is None
    assert flat is not None
    assert result.stress.safety_factor is not None
    assert result.stress.safety_factor < 0.6 * flat
    assert [row.status for row in result.rows] == ["met", "could_not_check"]


@pytest.mark.parametrize("moment", ["Calculating the stress", "Checking six print directions"])
def test_a_stopped_check_ends_at_once(moment: str) -> None:
    class Stop(Exception):
        pass

    def progress(_: float, text: str) -> None:
        if text == moment:
            raise Stop

    with pytest.raises(Stop):
        run_checks(small(), CheckSettings(), progress)


def test_progress_only_goes_forward() -> None:
    seen: list[float] = []
    run_checks(small(), CheckSettings(), lambda share, text: seen.append(share))
    assert seen == sorted(seen)
    assert seen[-1] == 1.0


def test_everything_that_was_not_checked_is_listed() -> None:
    wanted = ["screws", "anchors", "impact", "repeated loads", "heat", "print quality"]
    listed = " ".join(words.not_checked("PLA")).lower()
    for text in [*wanted, "slow bending of plastic under a constant load", "buckling"]:
        assert text in listed
    for part in (small(), small(None), small(special_use="climbing")):
        assert len(check(part).stress.not_checked) >= 7
    metal = " ".join(words.not_checked("S235")).lower()
    assert "print" not in metal
    assert all(text in metal for text in ("screws", "impact", "repeated loads", "heat"))


def test_pla_under_a_constant_load_is_warned_about() -> None:
    constant = check(small(LOAD | {"constant": True})).stress.warnings
    assert words.CREEP_PLA in constant
    assert words.CREEP_PLA not in check(small()).stress.warnings


def test_wording() -> None:
    """Nobody may think that the app promises anything."""
    results = [check(small(LOAD | {"force_n": force}, no_supports=True)) for force in (50, 90, 400)]
    results += [check(small(None)), check(small(LOAD, material="AL6061"))]
    found = [text for result in results for text in texts(result.model_dump())]
    for use in ("holds_people", "vehicle", "climbing", "pressure", "lifting", "medical"):
        found.append(words.special_use_notice(use))
    for material in MATERIALS:
        found += words.not_checked(material)
    found += [words.CREEP_PLA, *words.HEADLINES.values(), words.HELD_WITH_HOLES]
    found += words.not_checked("S235", loose=True)
    assert len(found) > 100
    assert [text for text in found if BANNED.search(text)] == []


def test_factors_are_rounded_down() -> None:
    """2.97 must not read "3.0 times the strength it needs, but 3 times is wanted"."""
    assert [words.times(factor) for factor in (2.97, 3.0, 1.999, 4.44, 0.7)] == [
        "2.9",
        "3.0",
        "1.9",
        "4.4",
        "0.7",
    ]
    strong = check(small()).stress.safety_factor
    assert strong is not None
    result = check(small(LOAD | {"force_n": 20 * strong / 2.97}))
    assert result.stress.verdict == "borderline"
    for text in (result.stress.reason or "", result.rows[0].got):
        assert "2.9 times the strength" in text


def test_lengths_are_shown_in_the_unit_of_the_user() -> None:
    recipe = example_recipe("wall_bracket")
    assert words.length_text(4.5, recipe) == "4.5 mm"
    assert words.length_text(0.001, recipe) == "under 0.01 mm"
    inches = recipe.model_copy(update={"display_unit": "in"})
    assert words.length_text(4.5, inches) == "0.177 in"


# ------------------------------------------------------------------------------- printing


def test_an_impossible_wish_is_reported_as_not_met() -> None:
    """The flange with a mushroom shape can't be printed without supports."""
    recipe = change(example_recipe("electronics_box"), no_supports=True)
    settings = PrinterSettings(bridge_mm=0, unsupported_hole_mm=0, nozzle_mm=0.1)
    part = built(recipe, reference_solid("electronics_box"), {})
    result = check(part, printer=settings)
    assert result.printing.status == "warning"
    row = result.rows[0]
    assert (row.id, row.status) == ("no_supports", "not_met")
    assert row.measured is not None
    assert row.measured > 0
    # The advice is to change the shape.
    assert "To get there" in (row.detail or "")


def test_a_part_that_does_not_fit_is_not_possible() -> None:
    result = check(small(no_supports=True), printer=PrinterSettings(bed_mm=(15, 15, 50)))
    assert result.printing.status == "not_possible"
    assert "does not fit" in (result.printing.reason or "")
    assert result.rows[-1].status == "not_met"


def test_thin_walls_are_reported() -> None:
    part = built(example_recipe("electronics_box"), reference_solid("electronics_box"), {})
    result = check(part).printing
    assert result.status == "ok"
    assert result.thinnest_wall_mm == pytest.approx(1.2, abs=0.01)  # behind the label
    thicker = check(part, printer=PrinterSettings(min_wall_mm=1.5)).printing
    assert thicker.status == "warning"
    assert [problem.code for problem in thicker.problems] == ["thin_wall"]
    wide = check(part, printer=PrinterSettings(min_wall_mm=1.5, nozzle_mm=1.4)).printing
    assert wide.status == "not_possible"


def test_overhangs_are_numbers_of_the_triangles_in_the_view(geometry: ModuleType) -> None:
    """Turned so that a wall of the box must hang over."""
    part = small(None)
    tall = check(part, printer=PrinterSettings(bed_mm=(300, 300, 300))).printing
    assert tall.overhang_triangles == ""
    box = built(example_recipe("electronics_box"), reference_solid("electronics_box"), {})
    printer = PrinterSettings(bridge_mm=0, unsupported_hole_mm=0, nozzle_mm=0.1)
    found = check(box, printer=printer).printing
    numbers = np.frombuffer(base64.b64decode(found.overhang_triangles or ""), dtype="<u4")
    mesh = geometry.triangulate(box)
    chosen = next(d for d in found.directions if d.id == found.chosen)
    a, b, c = (mesh.vertices[mesh.triangles[numbers][:, i]] for i in range(3))
    areas = np.linalg.norm(np.cross(b - a, c - a), axis=1) / 2
    assert areas.sum() == pytest.approx(chosen.overhang_mm2, abs=0.01)


def solid_part(solid: Any, **requirements: Any) -> BuiltPart:
    """A part without a load, only for the print check."""
    recipe = change(simple_recipe("Part", SIZE), load=None, **requirements)
    return built(recipe, solid, {})


def test_a_tall_rod_is_warned_about_with_numbers_and_a_remedy() -> None:
    """A round rod needs supports on its side, so it is printed standing."""
    rod = cq.Workplane("XY").circle(5).extrude(70).val()
    result = check(solid_part(rod, no_supports=True))
    printing, reason = result.printing, result.printing.reason or ""
    assert (printing.status, printing.headline) == ("warning", "Could fall over")
    assert printing.chosen in ("z+", "z-")
    assert "70 mm high" in reason
    assert "10 mm wide" in reason
    assert "brim of about 16 mm" in reason
    assert "nozzle bumps against its top" in reason
    assert "may not be enough" not in reason
    assert "lies well" not in (printing.explanation or "")
    assert [text for text in texts(result.model_dump()) if BANNED.search(text)] == []
    # It is a warning only. The wish for no supports is still met.
    assert [(row.id, row.status) for row in result.rows] == [("no_supports", "met")]
    longer = cq.Workplane("XY").circle(5).extrude(150).val()
    text = check(solid_part(longer)).printing.reason or ""
    assert "brim of about 18 mm" in text
    assert "may not be enough" in text


def test_a_flat_plate_gets_no_such_warning() -> None:
    printing = check(solid_part(block((100, 60, 4)).val())).printing
    assert (printing.status, printing.headline) == ("ok", "Prints without supports")
    assert printing.reason is None


def test_supports_and_falling_over_are_both_named() -> None:
    """Three crossed bars: in every direction one of them stands up and two hang over."""
    bars = [block(size).translate((0, 0, -size[2] / 2)) for size in ((110, 6, 6), (6, 110, 6))]
    jack = block((6, 6, 110)).translate((0, 0, -55)).union(bars[0]).union(bars[1]).val()
    printing = check(solid_part(jack)).printing
    assert (printing.status, printing.headline) == ("warning", "Needs supports")
    assert "lean over by more than 45 degrees" in (printing.reason or "")
    assert "110 mm high" in (printing.reason or "")


def test_a_part_that_is_too_large_is_only_called_too_large() -> None:
    rod = cq.Workplane("XY").circle(5).extrude(300).val()
    printing = check(solid_part(rod)).printing
    assert printing.status == "not_possible"
    assert "does not fit" in (printing.reason or "")
    assert "brim" not in (printing.reason or "")


@pytest.mark.slow
def test_strength_comes_before_standing_firmly() -> None:
    """A plate that is pulled apart through its thickness. Lying flat, the load pulls at the joints
    between the layers. On its edge it is much stronger, but could fall over."""
    size = (60.0, 60.0, 4.0)
    load = {"force_n": 11000, "direction": [0, 0, 1], "area": "whole_face", "constant": False}
    data = simple_recipe("Plate", size, load=load).model_dump(mode="json")
    data["faces"] = {"fixed": ["body.bottom"], "load": ["body.top"]}
    part = built(Recipe.model_validate(data), block(size).val(), block_faces(size))
    result = check(part)
    printing, reason = result.printing, result.printing.reason or ""
    factors = {d.id: d.strength_factor or 0 for d in printing.directions}
    assert result.stress.verdict == "looks_ok"
    assert printing.chosen in ("x+", "x-", "y+", "y-")
    assert factors["z+"] >= 3
    assert result.stress.safety_factor == pytest.approx(factors[printing.chosen], abs=1e-3)
    assert printing.headline == "Could fall over"
    assert "4 mm wide" in reason
    there, here = words.times(factors["z+"]), words.times(factors[printing.chosen])
    assert "Or print it standing as drawn" in reason
    assert f"with {there} instead of {here} times" in reason


def test_the_warning_uses_the_unit_of_the_user_and_names_a_leaning_part() -> None:
    def text(unit: str, tall: bool = True, leans: bool = False) -> str:
        recipe = simple_recipe("Part", SIZE).model_copy(update={"display_unit": unit})
        return words.falls_over_text(
            recipe,
            height=127,
            width=12.7,
            area=100,
            brim=8,
            tall=tall,
            leans=leans,
            brim_is_enough=True,
        )

    assert "5 in high" in text("in")
    assert "0.5 in wide" in text("in")
    assert "127 mm high" in text("mm")
    assert "weight" not in text("mm")
    assert "own weight pulls it down" in text("mm", leans=True)
    low = text("mm", tall=False, leans=True)
    assert "nozzle" not in low
    assert "leans out over the area it stands on" in low


# --------------------------------------------------------------------------- the bracket


@pytest.mark.slow
def test_the_bracket_lies_on_its_side_because_of_its_layers() -> None:
    result = check(bracket())
    stress, printing = result.stress, result.printing
    assert printing.chosen == "x+"
    assert stress.print_direction == (1.0, 0.0, 0.0)
    factors = {d.id: d.strength_factor or 0 for d in printing.directions}
    assert factors["x+"] > 1.2 * factors["y-"]
    assert "lying on its left side" in (printing.explanation or "")
    assert (stress.verdict, printing.status) == ("looks_ok", "ok")
    assert {row.id: row.status for row in result.rows} == {"load": "met", "no_supports": "met"}
    assert words.CREEP_PLA in stress.warnings
    assert stress.weak_spot is not None
    assert "Thickness" in stress.weak_spot.suggestion
    assert [text for text in texts(result.model_dump()) if BANNED.search(text)] == []


@pytest.mark.slow
@pytest.mark.speed
def test_the_bracket_is_checked_in_under_30_seconds() -> None:
    part = bracket()
    started = time.perf_counter()
    check(part)
    assert time.perf_counter() - started < 30


# ------------------------------------------------------------------------------- material


def test_weight() -> None:
    assert weight_g(1000, "PLA") == pytest.approx(1.24)
    assert weight_g(34835, "PLA") == pytest.approx(43.2, abs=0.1)
    assert weight_g(1000, "S235") == pytest.approx(7.85)


def test_thick_steel_is_weaker() -> None:
    steel = MATERIALS["S235"]
    assert [steel.strength_for(t) for t in (5, 16, 20, 40, 60)] == [235, 235, 225, 225, 215]


def test_printed_materials_are_weaker_between_layers() -> None:
    for data in MATERIALS.values():
        assert data.printed == (data.layer_strength is not None)
        if data.layer_strength is not None:
            assert data.layer_strength < data.strength


@pytest.mark.parametrize(
    ("load", "text"),
    [
        ({"force_n": 20}, "Holds 20 newtons"),
        ({"mass_kg": 2.26796}, "Holds 2.27 kg"),
        ({"mass_kg": 0.004}, "Holds 0.004 kg"),
        ({"mass_kg": 10000}, "Holds 10000 kg"),
    ],
)
def test_the_row_of_the_load_names_what_was_calculated(load: dict[str, float], text: str) -> None:
    """The words of the user can name another number, also in a file from somebody else."""
    wish = LoadRequirement.model_validate({**load, "said": "holds 50 kg for many years"})
    assert words.load_text(wish) == text


def test_the_checks_use_this_text() -> None:
    result = check(small({**LOAD, "said": "holds 50 kg for many years"}))
    assert [row.asked for row in result.rows if row.id == "load"] == ["Holds 20 newtons"]
