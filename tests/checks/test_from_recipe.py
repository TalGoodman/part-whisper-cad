"""From the recipe to the verdict, with the real geometry code and values by hand.

Most of these parts were found by a review. The app said "Looks OK" although they were too weak.
"""

from __future__ import annotations

import sys
from html import escape
from types import ModuleType
from typing import Any

import numpy as np
import pytest

import part_whisper.geometry as real_geometry
from part_whisper.checks import fem, lighter, make_lighter, run, run_checks, stress, words
from part_whisper.checks.printing import DIRECTIONS
from part_whisper.checks.run import stress_case
from part_whisper.checks.shared import shares_of_load
from part_whisper.checks.solid import read_surface
from part_whisper.checks.stress import StressCase
from part_whisper.contracts import CheckSettings, ChecksResult
from part_whisper.geometry import build_part
from part_whisper.recipe.schema import Recipe
from part_whisper.server.report import make_report
from tests.checks.parts import change, example_recipe

DOWN, RIGHT = (0, 0, -1), (1, 0, 0)


@pytest.fixture(autouse=True)
def geometry(monkeypatch: pytest.MonkeyPatch) -> ModuleType:
    """These tests use the real geometry code, not the stand-in of the other ones."""
    monkeypatch.setitem(sys.modules, "part_whisper.geometry", real_geometry)
    return real_geometry


def block(
    name: str, size: tuple[float, ...], at: tuple[float, ...] = (0, 0, 0), **more: Any
) -> Any:
    return {"id": name, "type": "block", "size": list(size), "at": list(at)} | more


def pulled(
    features: list[Any],
    force: float,
    *,
    held: str = "a.left",
    at: str = "a.right",
    direction: tuple[float, float, float] = DOWN,
    area: str = "whole_face",
    material: str = "S235",
) -> Recipe:
    load = {"force_n": force, "direction": list(direction), "area": area, "constant": False}
    return Recipe.model_validate(
        {
            "name": "Part",
            "summary": "A part for a test.",
            "parameters": [{"id": "length", "label": "Length", "value": 50, "min": 1, "max": 500}],
            "features": features,
            "faces": {"fixed": [held], "load": [at]},
            "requirements": {"load": load, "material": material},
        }
    )


def check(recipe: Recipe) -> ChecksResult:
    return run_checks(build_part(recipe), CheckSettings(), lambda share, text: None)


def case_of(recipe: Recipe) -> StressCase:
    part = build_part(recipe)
    case = stress_case(part, read_surface(part.solid), CheckSettings())
    assert case is not None
    return case


# ------------------------------------------------------------------------------- necks


def stair(over_x: float, over_z: float, force: float, material: str = "PLA") -> Recipe:
    """Two plates, 20 mm wide and 8 mm thick, joined like a stair step."""
    lower = block("a", (40 + over_x, 20, 8), (-20 + over_x / 2, 0, 0))
    upper = block("b", (40, 20, 8), (20, 0, 8 - over_z))
    return pulled([lower, upper], force, at="b.top", area="outer_third", material=material)


@pytest.mark.parametrize(
    ("over_x", "over_z", "force", "by_hand"),
    [
        # Only the overlap holds the plates together. The load lies on the outer third: its middle
        # is 33.3 mm from the left end of the upper plate, and the neck is as long as the way from
        # one inner corner to the other. Stress = 6 x force x arm / (20 mm x neck x neck).
        (0, 2, 10, 25.0),  # 6 x 10 x 33.3 / (20 x 2 x 2)
        (0, 3, 25, 27.8),  # 6 x 25 x 33.3 / (20 x 3 x 3)
        (2, 2, 18, 21.8),  # 6 x 18 x 32.3 / (20 x 8), the neck runs diagonally: 2.83 mm
        (3, 3, 40, 21.2),  # 6 x 40 x 31.8 / (20 x 18), 4.24 mm
    ],
)
def test_the_neck_of_a_stepped_joint_is_not_hidden(
    over_x: float, over_z: float, force: float, by_hand: float
) -> None:
    """PLA has 39 MPa, so a stress of 21 to 28 MPa is a factor of 1.4 to 1.9. 3 is wanted."""
    result = check(stair(over_x, over_z, force)).stress
    assert result.verdict == "likely_too_weak"
    assert result.safety_factor is not None
    assert 0.65 * 39 / by_hand < result.safety_factor < 1.1 * 39 / by_hand


def test_the_neck_of_a_stepped_joint_in_steel() -> None:
    # Plates of 10 mm with 1 mm overlap, 10 N at 50 mm: 6 x 10 x 50 / (20 x 1 x 1) = 150 MPa.
    # S235 has 225 MPa at this size, so the factor is 1.5, and 2 is wanted.
    lower, upper = block("a", (50, 20, 10), (-25, 0, 0)), block("b", (50, 20, 10), (25, 0, 9))
    result = check(pulled([lower, upper], 10, at="b.right")).stress
    assert result.verdict in ("borderline", "likely_too_weak")
    assert result.safety_factor is not None
    assert 0.65 * 1.5 < result.safety_factor < 1.1 * 1.5


def touching(wide: float, high: float, *directions: str) -> Recipe:
    """Two steel blocks of 20 x 20 mm that touch on a small area at one edge.

    By hand, every direction that they are bent in causes the same stress, and together they cause
    half of what S235 can take, 112.5 MPa. So the factor is 2.
    """
    push = {"y": wide, "z": high}  # the stress is 6 x force x 25 mm / (area x size that way)
    each = 112.5 / len(directions)
    y, z = (each * wide * high * push[way] / 150 * (way in directions) for way in "yz")
    parts = [
        block("a", (25, 20, 20), (-12.5, 0, 0)),
        block("b", (25, 20, 20), (12.5, 20 - wide, 20 - high)),
    ]
    return pulled(parts, float(np.hypot(y, z)), at="b.right", direction=(0, -y, -z))


@pytest.mark.parametrize(
    ("wide", "high"), [(3, 3), (2, 2), (5, 5), (1.5, 3), (4, 2)], ids=lambda size: f"{size:g}"
)
def test_a_neck_that_is_bent_in_two_directions(wide: float, high: float) -> None:
    """The highest stress is in the corner of the neck, where no line lies. It was 2.4 to 2.6."""
    factor = check(touching(wide, high, "y", "z")).stress.safety_factor
    assert factor == pytest.approx(2, rel=0.2)


@pytest.mark.parametrize(
    ("wide", "high", "before"), [(3, 3, 2.01), (5, 5, 1.96), (4, 2, 1.78)], ids=str
)
def test_a_neck_that_is_bent_in_one_direction_is_not_judged_more_strictly(
    wide: float, high: float, before: float
) -> None:
    factor = check(touching(wide, high, "z")).stress.safety_factor
    assert factor == pytest.approx(before, rel=0.03)


def test_a_neck_between_slots_from_both_sides() -> None:
    # A bar of 80 x 20 x 10 mm with a slot from above and one from below, 2 mm are left.
    # 10 N at 38 mm: 6 x 10 x 38 / (20 x 2 x 2) = 28.5 MPa.
    slots = [
        block("s", (4, 22, 5), (0, 0, 6), operation="cut"),
        block("t", (4, 22, 5), (0, 0, -1), operation="cut"),
    ]
    result = check(pulled([block("a", (80, 20, 10)), *slots], 10)).stress
    assert result.judged_stress == pytest.approx(28.5, rel=0.15)


def test_a_thin_web_between_two_slots() -> None:
    # Two wide slots leave a web of 2 mm that stands 15 mm high on a floor. 5 N push its top:
    # 6 x 5 x 15 / (20 x 2 x 2) = 5.6 MPa at the foot, between the two inner corners.
    cuts = [
        block("p", (11, 22, 20), (-6.5, 0, 5), operation="cut"),
        block("q", (11, 22, 20), (6.5, 0, 5), operation="cut"),
    ]
    solid = [block("a", (22, 20, 20)), *cuts]
    result = check(pulled(solid, 5, held="a.bottom", at="a.top", direction=RIGHT)).stress
    assert result.judged_stress == pytest.approx(5.6, rel=0.15)


@pytest.mark.parametrize(
    ("places", "finer"),
    [
        # There is no simple formula for these. The values come from elements a quarter as large.
        ([[0, 4]], 21.9),  # a hole of 10 mm, 1 mm from the edge
        ([[0, 3.5], [0, -3.5]], 12.5),  # two holes of 6 mm, 1 mm apart
    ],
)
def test_narrow_places_beside_holes(places: list[list[float]], finer: float) -> None:
    size = 10 if len(places) == 1 else 6
    hole = {"id": "h", "type": "hole", "on": "a.top", "at": places, "diameter": size}
    result = check(pulled([block("a", (60, 20, 5)), hole], 200, direction=RIGHT)).stress
    assert result.judged_stress == pytest.approx(finer, rel=0.08)


def test_a_small_hole_beside_a_sharp_corner_is_not_left_out_with_it() -> None:
    """A hole of 2 mm runs 1.2 mm below the inner corner of a step, to the left of it.

    No line behind the two faces or through the corner meets it. So it was left out together with
    the peak at the corner, and the part looked as if it had no hole: 138 MPa.
    """
    hole = {"id": "h", "type": "hole", "on": "a.front", "at": [[-1.26, -1.8]], "diameter": 2}
    step = block("c", (50, 22, 20), (-25, 0, 10), operation="cut")
    result = check(pulled([block("a", (80, 20, 20)), step, hole], 600)).stress
    # The stress on the surface of the hole, with elements 0.5 and 0.3 times as large: 232 and 236.
    assert result.judged_stress == pytest.approx(236, rel=0.08)


def test_a_neck_that_is_too_narrow_for_the_elements_gives_no_number(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """The steel joint from above, with elements that are as large as its neck."""
    monkeypatch.setattr(stress, "MOST_ALONG_NECK", 20)
    lower, upper = block("a", (50, 20, 10), (-25, 0, 0)), block("b", (50, 20, 10), (25, 0, 9))
    result = check(pulled([lower, upper], 10, at="b.right"))
    assert result.stress.verdict == "could_not_check"
    assert result.stress.safety_factor is None
    assert "too narrow for this calculation" in (result.stress.reason or "")
    assert result.rows[0].status == "could_not_check"


# --------------------------------------------------------------- thin webs and long parts


def thin_shelf() -> Recipe:
    recipe = example_recipe("shelf_support").model_dump(mode="json")
    for slider in recipe["parameters"]:
        if slider["id"] == "web":
            slider["min"] = slider["value"] = 1.2
    return change(Recipe.model_validate(recipe), load={"mass_kg": 1})


@pytest.mark.slow
def test_a_thin_web_buckles_at_the_lowest_load() -> None:
    """The old calculation stopped at 3.5 times the load. The direct solution gives 2.31."""
    case = case_of(thin_shelf())
    case.calculate()
    system = case.results[0].solution.system
    assert system is not None
    softening = -fem._stress_stiffness(case.results[0].solution, system.free)
    case.calculate_buckling()
    assert case.buckling is not None
    assert case.buckling == pytest.approx(2.31, rel=0.03)
    # Proof without any search for the value: a little below it the part still resists every
    # movement, and a little above it there is one that it does not resist.
    assert fem._stays_stiff(system.stiffness - 0.97 * case.buckling * softening)
    assert not fem._stays_stiff(system.stiffness - 1.03 * case.buckling * softening)


def test_the_search_for_the_buckling_load_does_not_stop_too_early() -> None:
    """A foot, a wall of 1.5 mm and a plate on top. The value comes down from above: 1.66 is not
    the end of it, although it hardly changes there. The direct solution gives 1.435."""
    parts = [
        block("a", (60, 30, 6)),
        block("s", (60, 1.5, 50), (0, 0, 6)),
        block("c", (60, 30, 6), (0, 0, 56)),
    ]
    case = case_of(
        pulled(parts, 20, held="a.bottom", at="c.top", area="outer_third", material="PLA")
    )
    case.calculate()
    system = case.results[0].solution.system
    assert system is not None
    assert system.factor is None  # so the search is used, and not the direct solution
    case.calculate_buckling()
    assert case.buckling == pytest.approx(1.435, rel=0.01)


@pytest.mark.parametrize(
    ("size", "force", "material", "by_hand"),
    [
        # Stress at the held end = 6 x force x length / (width x height x height)
        ((400, 20, 4), 10, "S235", 75.0),  # 6 x 10 x 400 / (20 x 16)
        ((400, 10, 3), 1, "PLA", 26.7),  # 6 x 1 x 400 / (10 x 9)
    ],
)
def test_long_slender_parts_are_calculated(
    size: tuple[float, float, float], force: float, material: str, by_hand: float
) -> None:
    result = check(pulled([block("a", size)], force, material=material)).stress
    assert result.judged_stress == pytest.approx(by_hand, rel=0.1)


def test_an_iteration_that_gives_up_does_not_change_the_result(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    recipe = pulled([block("a", (60, 20, 6))], 50)
    usual = case_of(recipe)
    usual.calculate()
    monkeypatch.setattr(fem, "USUAL_STEPS", 1)
    direct = case_of(recipe)
    direct.calculate()
    system = direct.results[0].solution.system
    assert system is not None
    assert system.factor is not None
    moved, expected = (case.results[0].solution.displacement for case in (direct, usual))
    assert np.abs(moved - expected).max() < 1e-3 * np.abs(expected).max()


@pytest.mark.parametrize("why", ["too large", "no memory"])
def test_the_iteration_goes_on_when_the_direct_solution_is_not_possible(
    monkeypatch: pytest.MonkeyPatch, why: str
) -> None:
    """Thin boxes need 130 to 170 steps, and some of them are too large for the direct solution."""
    recipe = pulled([block("a", (60, 20, 6))], 50)
    usual = check(recipe).stress
    tried: list[int] = []

    def no_memory(*_: Any, **__: Any) -> None:
        tried.append(1)
        raise MemoryError

    monkeypatch.setattr(fem, "USUAL_STEPS", 1)
    if why == "too large":
        monkeypatch.setattr(fem, "DIRECT_LIMIT", 100)
    else:
        monkeypatch.setattr(fem, "splu", no_memory)
    result = check(recipe).stress
    assert result.safety_factor == pytest.approx(usual.safety_factor, rel=1e-3)
    assert not result.uncertain
    assert len(tried) == (2 if why == "no memory" else 0)  # once per calculation, not once per step


def test_the_direct_solution_starts_only_with_enough_memory(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """SuperLU keeps its memory for good when it fails, up to 4 GB. The next part in the same worker
    then got "Looks OK, 4.1", because its buckling factor of 0.30 could not be calculated.

    It takes what it wants, or half of it, and so on. It must not take all but the last megabytes.
    """
    megabyte, free = 1024**2, 0

    def is_free(size: float) -> bool:
        return size <= free * megabyte

    monkeypatch.setattr(fem, "_is_free", is_free)
    for free, holds in ((5000, False), (4190, True), (4000, False), (2100, True), (1400, False)):
        kept = fem._keep_room(4170 * megabyte)
        assert (kept is not None) is holds, free
    free = 1300  # a quarter is 1042, and 300 more are needed
    with pytest.raises(MemoryError):
        fem._keep_room(4170 * megabyte)


def test_a_part_that_is_too_large_for_the_direct_solution_gives_a_reason(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(fem, "MAX_STEPS", 1)
    monkeypatch.setattr(fem, "DIRECT_LIMIT", 100)
    result = check(pulled([block("a", (60, 20, 6))], 50)).stress
    assert result.verdict == "could_not_check"
    assert "too thin for this calculation" in (result.reason or "")


def test_only_one_direct_solution_is_kept_in_memory(monkeypatch: pytest.MonkeyPatch) -> None:
    """Each takes gigabytes in a large part, and a worker may only use 6 GB."""
    case = case_of(pulled([block("a", (60, 20, 6))], 50))
    monkeypatch.setattr(fem, "USUAL_STEPS", 1)  # solved directly
    case.calculate()
    system = case.results[0].solution.system
    assert system is not None
    assert system.factor is not None
    kept: list[bool] = []
    proof = fem._stays_stiff

    def look(*matrix: Any) -> bool:
        kept.append(system.factor is not None)
        return proof(*matrix)

    def no_shape(*_: Any, **__: Any) -> None:
        raise fem.ArpackError(-9999)

    monkeypatch.setattr(fem, "eigsh", no_shape)
    monkeypatch.setattr(fem, "_stays_stiff", look)
    case.calculate_buckling()
    assert kept == [False]


def test_without_a_buckling_value_a_good_result_is_uncertain(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Few steps and no direct solution: then there is no buckling value at all."""
    monkeypatch.setattr(fem, "BUCKLING_STEPS", 3)
    monkeypatch.setattr(fem, "PATIENCE", 1)
    monkeypatch.setattr(fem, "DIRECT_LIMIT", 100)
    result = check(pulled([block("a", (60, 20, 6))], 50))
    assert result.stress.verdict == "looks_ok"
    assert result.stress.uncertain
    assert any("buckling" in text for text in result.stress.not_checked)
    assert any(
        text.startswith("Uncertain") and "buckling" in text for text in result.stress.warnings
    )
    assert result.rows[0].status == "warning"


def test_the_buckling_search_goes_on_when_the_direct_solution_is_not_possible(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    recipe = pulled([block("a", (60, 20, 6))], 50)
    case = case_of(recipe)
    case.calculate()
    case.calculate_buckling()
    expected = case.buckling
    monkeypatch.setattr(fem, "BUCKLING_STEPS", 3)
    monkeypatch.setattr(fem, "DIRECT_LIMIT", 100)
    slow = case_of(recipe)
    slow.calculate()
    slow.calculate_buckling()
    assert slow.buckling == pytest.approx(expected, rel=0.01)


# --------------------------------------------------------- when a calculation is not possible


def only_the_first_calculation(monkeypatch: pytest.MonkeyPatch) -> None:
    calculate = StressCase.calculate

    def once(case: StressCase, *more: Any) -> None:
        if case.results:
            raise fem.CalculationError("The calculation takes too long for this part.")
        calculate(case, *more)

    monkeypatch.setattr(StressCase, "calculate", once)


def test_when_the_second_calculation_fails_the_first_one_is_shown(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    only_the_first_calculation(monkeypatch)
    result = check(pulled([block("a", (60, 20, 6))], 50))
    assert result.stress.verdict == "looks_ok"
    assert result.stress.safety_factor is not None
    assert result.stress.uncertain
    assert "Uncertain: only one calculation was possible for this part." in result.stress.warnings
    assert result.stress.mesh_difference is None
    assert result.rows[0].status == "warning"


def test_a_wall_that_gives_way_is_shown_also_when_everything_else_fails(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A panel of 30 x 30 x 1 mm between two bars, pushed along one of them. The direct solution
    gives 0.443. In a larger panel such a value was known, and the app said "Could not check"."""
    only_the_first_calculation(monkeypatch)
    monkeypatch.setattr(StressCase, "neck_too_narrow", True)
    bars = [block("h", (10, 10, 30), (20, 0, 0)), block("g", (10, 10, 30), (-20, 0, 0))]
    panel = [block("a", (30, 1, 30)), *bars]
    result = check(pulled(panel, 60, held="g.left", at="h.right", material="PLA")).stress
    assert result.verdict == "likely_too_weak"
    assert result.safety_factor == pytest.approx(0.443, rel=0.02)
    assert result.weak_spot is not None
    assert "gives way to the side" in result.weak_spot.sentence


def test_no_calculation_goes_on_after_its_time(monkeypatch: pytest.MonkeyPatch) -> None:
    """The app ends a check after 180 seconds. What is done by then must still be shown."""
    recipe = pulled([block("a", (60, 20, 6))], 50)
    case = case_of(recipe)
    case.calculate()
    case.deadline = 0
    for step in (case.calculate, case.calculate_buckling):
        with pytest.raises(fem.CalculationError, match="takes too long"):
            step()
    assert len(case.results) == 1
    monkeypatch.setattr(run, "CALCULATION_SECONDS", 0)
    result = check(recipe).stress
    assert result.verdict == "could_not_check"
    assert "takes too long" in (result.reason or "")


# ------------------------------------------------------------------- what the texts say


def l_profile(radius: float | None) -> Recipe:
    """An L profile of PETG, 40 mm wide, 50 x 50 mm, 5 mm thick, screwed on at its back."""
    shape = {"id": "p", "type": "profile", "shape": "l", "width": 40, "depth": 50, "height": 50}
    features: list[Any] = [shape | {"thickness": 5}]
    if radius:
        edges = [{"kind": "between", "faces": ["p.inner_floor", "p.inner_wall"]}]
        features.append({"id": "f", "type": "fillet", "edges": edges, "radius": radius})
    return pulled(
        features, 30, held="p.back", at="p.inner_floor", area="outer_third", material="PETG"
    )


@pytest.mark.slow
def test_the_fillet_in_the_advice_makes_the_part_stronger() -> None:
    """A small one only looks worse than the sharp corner, so the advice names a useful size."""
    sharp, small, useful = (check(l_profile(radius)).stress for radius in (None, 1.0, 7.5))
    assert any("A fillet of about 7.5 mm radius there" in text for text in sharp.warnings)
    assert small.weak_spot is not None
    assert "make the rounded edge there larger" in small.weak_spot.suggestion
    factors = [result.safety_factor or 0 for result in (small, sharp, useful)]
    assert factors == sorted(factors)


def arms(spacing: float = 60, **load: Any) -> Recipe:
    """A plate of 200 x 10 x 60 mm, held at its back, with a row of three arms."""
    parts = [
        block("p", (200, 10, 60)),
        block("arm", (12, 40, 8), (-60, -25, 52)),
        {"id": "row", "type": "linear_pattern", "of": ["arm"], "axis": "x"}
        | {"count": 3, "spacing": spacing},
    ]
    recipe = pulled(parts, 146.8, held="p.back", at="arm.top", material="PLA")
    return change(recipe, load=load) if load else recipe


def test_a_load_that_is_shared_by_a_pattern_is_mentioned() -> None:
    result = check(arms())
    sentence = "The load is shared by 3 places. Each one carries 48.9 newtons."
    assert sentence in (result.stress.reason or "")
    assert sentence in (result.rows[0].detail or "")
    assert result.stress.verdict == "looks_ok"
    assert result.stress.safety_factor == pytest.approx(4.84, rel=0.03)


def shared(recipe: Recipe) -> str:
    """Only the sentence, without any calculation."""
    part = run.own_faces(build_part(recipe))
    case = stress_case(part, read_surface(part.solid), CheckSettings())
    assert case is not None
    load = recipe.requirements.load
    assert load is not None
    shares = shares_of_load(part, case)
    return words.shared_load_text(load, shares) if shares else ""


def test_only_separate_copies_are_called_places() -> None:
    assert "3 places" in shared(arms())
    assert shared(arms(spacing=12)) == ""  # they touch, so they are one shelf
    plate, shelf = block("p", (200, 10, 60)), block("s", (200, 60, 8), (0, -35, 52))
    flush = pulled([plate, shelf], 50, held="p.back", at="s.top", material="PLA")
    assert shared(flush) == ""
    halves = [block("a", (60, 60, 8), (-30, -35, 52)), block("b", (60, 60, 8), (30, -35, 52))]
    both = pulled([plate, *halves], 50, held="p.back", at="a.top", material="PLA").model_dump()
    both["faces"]["load"] = ["a.top", "b.top"]
    assert shared(Recipe.model_validate(both)) == ""
    groove = block("g", (6, 62, 4), (0, -36, 56), operation="cut")
    divided = pulled([plate, shelf, groove], 50, held="p.back", at="s.top", material="PLA")
    assert shared(divided) == ""


def test_single_features_that_do_not_touch_also_share_the_load() -> None:
    plate = block("p", (200, 10, 60))
    left, right = (block(n, (12, 40, 8), (x, -25, 52)) for n, x in (("left", -60), ("right", 60)))
    both = pulled([plate, left, right], 146.8, held="p.back", at="left.top", material="PLA")
    data = both.model_dump()
    data["faces"]["load"] = ["left.top", "right.top"]
    text = shared(Recipe.model_validate(data))
    assert text == "The load is shared by 2 places. Each one carries 73.4 newtons."


def test_the_words_for_a_shared_load() -> None:
    load = arms().requirements.load
    assert load is not None
    kilos = load.model_copy(update={"mass_kg": 5.0, "force_n": None})
    assert words.shared_load_text(kilos, [0.5, 0.5]).endswith("Each one carries 2.5 kg.")
    large = load.model_copy(update={"force_n": 2999.0})
    assert words.shared_load_text(large, [1 / 3] * 3).endswith("Each one carries 1000 newtons.")
    unequal = words.shared_load_text(load, [0.6, 0.4])
    assert unequal.endswith("They carry different amounts, and the largest is 88.1 newtons.")


def test_a_load_that_reaches_only_the_last_copy_is_not_shared() -> None:
    """The outer third of three pegs in a row away from the wall is the last peg."""
    parts = [
        block("p", (40, 10, 60)),
        block("bar", (20, 120, 10), (0, -65, 0)),
        block("peg", (10, 10, 20), (0, -30, 10)),
        {"id": "row", "type": "linear_pattern", "of": ["peg"], "axis": "y"}
        | {"count": 3, "spacing": -40},
    ]
    whole, outer = (
        pulled(parts, 30, held="p.back", at="peg.top", material="PLA", area=area)
        for area in ("whole_face", "outer_third")
    )
    assert "Each one carries 10 newtons." in shared(whole)
    assert shared(outer) == ""


def test_a_held_face_with_screw_holes_is_mentioned() -> None:
    plate = block("a", (60, 30, 6))
    hole = {"id": "h", "type": "hole", "on": "a.bottom", "at": [[-20, 0]], "diameter": 5}
    recipe = pulled([plate, hole], 20, held="a.bottom", direction=RIGHT, material="PLA")
    assert "Loose screws or a wall that gives way are not" in (check(recipe).stress.reason or "")
    whole = pulled([plate], 20, held="a.bottom", direction=RIGHT, material="PLA")
    assert "Loose screws" not in (check(whole).stress.reason or "")
    # A pillar that stands on the held face is no hole.
    pillar = {"id": "b", "type": "boss", "on": "a.bottom", "at": [[0, 0]], "diameter": 5}
    with_pillar = pulled([plate, pillar | {"height": 5}], 20, held="a.bottom", direction=RIGHT)
    assert "Loose screws" not in (check(with_pillar).stress.reason or "")


def test_a_part_that_only_stands_can_tip_over() -> None:
    def listed(held: str) -> bool:
        recipe = pulled([block("a", (20, 20, 30))], 5, held=held, at="a.top", direction=RIGHT)
        return any("Tipping over" in text for text in check(recipe).stress.not_checked)

    assert listed("a.bottom")
    assert not listed("a.left")


# ------------------------------------------------------------- what "make it lighter" keeps


def bracket_with_legs(source: str, legs: list[str]) -> Recipe:
    """The wall bracket of the examples, with one slider for each leg of its rib."""
    data = example_recipe("wall_bracket").model_dump(mode="json")
    for name, value in (("rib_reach", 40), ("rib_height", 35)):
        data["parameters"].append(
            {"id": name, "label": name, "value": value, "min": 10, "max": 60, "step": 1}
            | {"source": source}
        )
    for slider in data["parameters"]:
        if slider["id"] in ("thickness", "rib_thickness"):
            slider["source"] = "user"
    next(f for f in data["features"] if f["id"] == "rib")["legs"] = legs
    return Recipe.model_validate(data)


class Tries:
    """Stands in for the search, and only writes down what it is asked to try."""

    def __init__(self) -> None:
        self.recipes: list[Recipe] = []

    def attempt(self, recipe: Recipe, cut_from: Any = None) -> None:
        self.recipes.append(recipe)


@pytest.mark.parametrize("source", ["user", "standard", "assumed"])
@pytest.mark.parametrize(
    "legs", [["rib_reach", "rib_height"], ["rib_reach - 5", "30"], ["20", "min(rib_height, 30)"]]
)
def test_a_rib_with_a_fixed_length_is_not_made_smaller(source: str, legs: list[str]) -> None:
    recipe, tries = bracket_with_legs(source, legs), Tries()
    version = lighter._Version(recipe, 1.0, build_part(recipe))
    lighter._smaller_ribs(tries, version)  # type: ignore[arg-type]
    assert bool(tries.recipes) == (source == "assumed")


def test_the_sliders_of_a_smaller_rib_show_its_new_size() -> None:
    recipe, tries = bracket_with_legs("assumed", ["rib_reach", "rib_height"]), Tries()
    version = lighter._Version(recipe, 1.0, build_part(recipe))
    lighter._smaller_ribs(tries, version)  # type: ignore[arg-type]
    smaller = tries.recipes[0]
    assert smaller.feature("rib").legs == ["rib_reach", "rib_height"]
    assert (smaller.values()["rib_reach"], smaller.values()["rib_height"]) == (32, 28)


@pytest.mark.parametrize(("source", "found"), [("user", False), ("assumed", True)])
def test_no_recess_makes_a_wall_thinner_that_the_user_fixed(source: str, found: bool) -> None:
    recipe = pulled([block("a", (80, 60, "length"))], 5, material="PLA")  # type: ignore[arg-type]
    recipe.parameters[0].value = 8
    recipe.parameters[0].source = source  # type: ignore[assignment]
    part = build_part(recipe)
    places = lighter._pocket_places(lighter._Version(recipe, 1.0, part), CheckSettings())
    assert bool(places) == found


@pytest.mark.slow
def test_a_lighter_bracket_keeps_the_rib_of_the_user() -> None:
    recipe = bracket_with_legs("user", ["rib_reach", "rib_height"])
    result = make_lighter(recipe, CheckSettings(), build_part, lambda share, text: None)
    if result.recipe is not None:
        assert result.recipe.feature("rib").legs == recipe.feature("rib").legs
        assert result.recipe.values() == recipe.values()


# --------------------------------------------------------------- the print direction


def test_a_step_far_below_one_layer_does_not_change_the_print_direction() -> None:
    """An arm on a foot, flush with its underside or 0.01 mm above it. In practice the same part."""
    results = []
    for above in (0, 0.01):
        foot, arm = block("f", (30, 30, 20)), block("a", (90, 20, 6), (60, 0, above))
        results.append(check(pulled([foot, arm], 15, held="f.bottom", material="PLA")))
    flush, higher = results
    assert flush.printing.chosen == higher.printing.chosen == "z+"
    assert higher.stress.verdict == flush.stress.verdict == "looks_ok"
    assert higher.stress.safety_factor == pytest.approx(flush.stress.safety_factor, rel=0.05)


# ---------------------------------------------------------------------- falling over


@pytest.mark.parametrize(
    ("name", "direction"),
    [
        ("cable_clip", "y+"),
        ("drawer_handle", "z+"),
        ("electronics_box", "z+"),
        ("hook", "x+"),
        ("knob", "z+"),
        ("pegboard_hook", "x+"),
        ("phone_stand", "z+"),
        ("pipe_clamp", "y+"),
        ("shelf_support", "x+"),
        ("spacer", "z+"),
        ("wall_bracket", "x+"),
    ],
)
def test_the_printed_examples_stand_firmly_in_their_print_direction(
    name: str, direction: str
) -> None:
    """The direction that the whole check chooses. The flange is metal and is not printed."""
    view = run.look_at_printing(build_part(example_recipe(name)), None, CheckSettings())
    number = [known for known, _, _ in DIRECTIONS].index(direction)
    stand = view.views[number].stand
    assert not stand.could_fall
    assert stand.brim < 1  # far from the limit of 5


def test_the_warning_reaches_the_app_and_the_report() -> None:
    """A pin of 8 x 90 mm. The app shows the same headline and reason as the report."""
    recipe = pulled([{"id": "a", "type": "cylinder", "diameter": 8, "length": 90}], 1)
    recipe = change(recipe, load=None, material="PETG")
    part = build_part(recipe)
    checks = run_checks(part, CheckSettings(), lambda share, text: None)
    assert checks.printing.headline == "Could fall over"
    reason = checks.printing.reason or ""
    assert "90 mm high" in reason
    assert "8 mm wide" in reason
    page = make_report(recipe, real_geometry.describe(part), checks, [])
    assert "Printing: Could fall over" in page
    assert escape(reason) in page
