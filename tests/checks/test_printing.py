"""The print check: overhangs, holes, bridges, and the choice of the print direction."""

from __future__ import annotations

from typing import Any

import cadquery as cq
import numpy as np
import pytest

from part_whisper.checks import printing
from part_whisper.checks.printing import (
    DIRECTIONS,
    Overhang,
    Stand,
    direction_result,
    explain,
    firmer,
    look_from,
    rank,
    read_model,
)
from part_whisper.contracts import PrinterSettings, Verdict
from tests.checks.parts import bracket, built, example_recipe, reference_solid, triangulate

NUMBER = {name: i for i, (name, _, _) in enumerate(DIRECTIONS)}


def look(solid: Any, direction: str = "z+", **printer: Any) -> Overhang:
    part = built(example_recipe("wall_bracket"), solid, {})
    up = DIRECTIONS[NUMBER[direction]][1]
    return look_from(read_model(solid, triangulate(part)), up, PrinterSettings(**printer))


def box(x: float, y: float, z: float) -> cq.Workplane:
    return cq.Workplane("XY").box(x, y, z, centered=(True, True, False))


# --------------------------------------------------------------------------- the bracket


def test_directions_of_the_example_bracket() -> None:
    """Its rib is at the left edge, so it can lie on its left side without supports."""
    solid = bracket().solid
    found = {name: look(solid, name) for name in NUMBER}
    assert {name for name, view in found.items() if not view.needs_supports} == {"x+", "z+", "y-"}
    # Left side: the profile (50 x 5 + 55 x 5) and the triangle of the rib.
    assert found["x+"].contact == pytest.approx(525 + 700, abs=1)
    assert found["z+"].contact == pytest.approx(60 * 50, abs=1)
    assert found["x-"].area == pytest.approx(700, abs=1)
    assert found["y-"].height == pytest.approx(50)


def test_a_rib_in_the_middle_hangs_over_when_the_bracket_lies_on_its_side() -> None:
    """A bracket with its rib in the middle: 0 mm2 on its back, about 732 mm2 on its side."""
    wall = box(60, 5, 60).translate((0, 22.5, 0))
    floor = box(60, 50, 5)
    rib = (
        cq.Workplane("YZ").moveTo(20, 5).lineTo(20, 44.5).lineTo(-17, 5).close().extrude(2.5, True)
    )
    solid = wall.union(floor).union(rib).clean().val()
    assert look(solid, "y-").area == 0
    side = look(solid, "x+")
    assert side.needs_supports
    assert side.area == pytest.approx(37 * 39.5 / 2, rel=0.01)


# -------------------------------------------------------------------- single overhangs


@pytest.mark.parametrize(("angle", "needed"), [(30, False), (45, False), (48, True), (60, True)])
def test_only_steep_overhangs_need_supports(angle: float, needed: bool) -> None:
    """The angle is measured from a vertical wall."""
    out = 20 * np.tan(np.radians(angle))
    solid = (
        cq.Workplane("XZ")
        .polyline([(0, 0), (20, 0), (20 + out, 20), (20 + out, 25), (0, 25)])
        .close()
        .extrude(20)
        .val()
    )
    view = look(solid)
    assert view.needs_supports == needed
    if needed:
        assert view.area == pytest.approx(20 * np.hypot(20, out), rel=0.01)
    assert not look(solid, overhang_deg=65).needs_supports


@pytest.mark.parametrize(("diameter", "needed"), [(4.5, False), (8, False), (9, True)])
def test_small_round_holes_print_without_supports(diameter: float, needed: bool) -> None:
    solid = box(30, 20, 30).faces("<Y").workplane(origin=(0, 0, 15)).hole(diameter).val()
    assert look(solid).needs_supports == needed
    assert look(solid, unsupported_hole_mm=5).needs_supports == (diameter > 5)


@pytest.mark.parametrize(("width", "needed"), [(5, False), (10, False), (11, True)])
def test_short_bridges_print_without_supports(width: float, needed: bool) -> None:
    """A flat roof is fine when it ends on a wall on both sides and is short enough."""
    solid = box(40, 20, 30).cut(box(width, 20, 15)).val()
    assert look(solid).needs_supports == needed


def test_a_roof_with_one_wall_is_no_bridge() -> None:
    solid = box(40, 20, 30).cut(box(8, 20, 15).translate((16, 0, 0))).val()
    view = look(solid)
    assert view.needs_supports
    assert view.area == pytest.approx(8 * 20, rel=0.01)


@pytest.mark.parametrize(("depth", "needed"), [(0.8, False), (1.5, True)])
def test_a_ledge_of_two_printed_lines_needs_no_supports(depth: float, needed: bool) -> None:
    solid = box(40, 20, 15).union(box(40 + 2 * depth, 20, 15).translate((0, 0, 15))).val()
    assert look(solid).needs_supports == needed


@pytest.mark.parametrize(("above", "needed"), [(0, False), (0.01, False), (0.2, True), (1, True)])
def test_a_step_far_below_one_layer_is_no_overhang(above: float, needed: bool) -> None:
    """An arm beside a foot, a little above the print bed. 0.01 mm disappears in the print."""
    solid = box(30, 30, 20).union(box(90, 20, 6).translate((60, 0, above))).val()
    assert look(solid).needs_supports == needed
    assert look(solid).contact == pytest.approx(900 if needed else 900 + 1800, rel=1e-3)


@pytest.mark.parametrize(("width", "needed"), [(8, False), (14, True)])
@pytest.mark.parametrize("step", [0, 0.01])
def test_a_tiny_step_does_not_divide_a_bridge(width: float, needed: bool, step: float) -> None:
    """A tunnel whose ceiling has a step in the middle. Only its full width counts."""
    left = box(width / 2, 50, 10).translate((-width / 4, 0, 0))
    right = box(width / 2, 50, 10 + step).translate((width / 4, 0, 0))
    solid = box(40, 40, 20).cut(left).cut(right).val()
    assert look(solid).needs_supports == needed


def test_the_round_ends_of_a_slot_do_not_count_as_a_bridge() -> None:
    """The flat roof of a 12 x 5 mm slot is only 7 mm wide."""
    wall = box(40, 3, 30)
    slot = wall.faces("<Y").workplane(origin=(0, 0, 15)).slot2D(12, 5).cutThruAll().val()
    assert not look(slot).needs_supports


def test_a_part_that_starts_in_the_air_needs_supports() -> None:
    """A pin hangs from a roof. Its flat end is small, but nothing is below it."""
    roof = box(8, 20, 5).translate((0, 0, 20))
    walls = box(4, 20, 25).translate((-6, 0, 0)).union(box(4, 20, 25).translate((6, 0, 0)))
    pin = cq.Workplane("XY", origin=(0, 0, 12)).circle(0.3).extrude(9)
    view = look(walls.union(roof).union(pin).val())
    assert view.needs_supports
    assert view.starts_in_air


def test_the_box_prints_standing() -> None:
    """Cable slot and label recess are within the limits. Lying on a side, a wall hangs over."""
    solid = reference_solid("electronics_box")
    assert not look(solid, "z+").needs_supports
    assert look(solid, "x+").area > 1000
    assert look(solid, "z-").needs_supports


# ---------------------------------------------------------------------- falling over


def rod(diameter: float, height: float) -> cq.Workplane:
    return cq.Workplane("XY").circle(diameter / 2).extrude(height)


def test_a_tall_thin_rod_could_fall_over() -> None:
    """A rod of 10 x 150 mm. Its foot is 10 mm wide, 78.5 mm2."""
    stand = look(rod(10, 150).val()).stand
    assert stand.could_fall
    assert stand.width == pytest.approx(10, rel=0.02)
    assert stand.area == pytest.approx(np.pi * 25, rel=0.02)
    # By hand: I = pi d^4 / 64, and the brim is H^2 d / I / 1920 * 300.
    by_hand = 150**2 * 10 / (np.pi * 10**4 / 64) / 1920 * 300
    assert stand.brim == pytest.approx(by_hand, rel=0.06)
    assert stand.useful_brim == 18
    assert not stand.leans


def test_the_same_rod_is_fine_when_it_is_short() -> None:
    """The limit for a rod of 10 mm is a height of about 40 mm."""
    assert not look(rod(10, 36).val()).stand.could_fall
    assert look(rod(10, 43).val()).stand.could_fall


def test_a_thin_upright_wall_could_fall_over() -> None:
    """Its foot is long, but only 2 mm wide. Lying flat it is fine."""
    wall = box(100, 2, 80).val()
    assert look(wall, "z+").stand.could_fall
    assert look(wall, "z+").stand.width == pytest.approx(2)
    assert not look(wall, "y+").stand.could_fall


def test_a_turned_and_moved_wall_is_judged_like_a_straight_one() -> None:
    straight = look(box(100, 3, 80).val()).stand
    turned = box(100, 3, 80).rotate((0, 0, 0), (0, 0, 1), 33).translate((70, -40, 5))
    turned = look(turned.val()).stand
    assert turned.width == pytest.approx(3)
    assert turned.brim == pytest.approx(straight.brim)


def test_a_tall_part_with_a_wide_foot_stands_firmly() -> None:
    pole = rod(10, 150)
    assert look(pole.val()).stand.could_fall
    assert not look(pole.union(rod(60, 4)).val()).stand.could_fall


@pytest.mark.parametrize("size", [(100, 80, 3), (40, 40, 2), (10, 10, 1), (200, 15, 5)])
def test_a_flat_plate_stands_firmly(size: tuple[float, float, float]) -> None:
    stand = look(box(*size).val()).stand
    assert not stand.could_fall
    assert stand.brim < 1
    assert stand.area == pytest.approx(size[0] * size[1])


def test_small_feet_far_apart_stand_firmly() -> None:
    """Four feet touch the bed with only 64 mm2. What counts is how far apart they are."""
    table = box(60, 60, 50).translate((0, 0, 50))
    for x in (-28, 28):
        for y in (-28, 28):
            table = table.union(box(4, 4, 51).translate((x, y, 0)))
    stand = look(table.val()).stand
    assert stand.area == pytest.approx(64)
    assert stand.width == pytest.approx(60)
    assert not stand.could_fall
    # The same area in one place does not hold the same part.
    assert look(box(60, 60, 50).translate((0, 0, 50)).union(box(8, 8, 51)).val()).stand.could_fall


@pytest.mark.parametrize(("height", "warned"), [(39.9, False), (40, True), (40.1, True)])
def test_a_part_exactly_at_the_limit(height: float, warned: bool) -> None:
    """Foot 24 x 5 mm: I = 24 * 5^3 / 12 = 250, and 40^2 * 5 / 250 / 1920 * 300 = 5 mm of brim."""
    stand = look(box(24, 5, height).val()).stand
    assert stand.brim == pytest.approx(5 * (height / 40) ** 2)
    assert stand.could_fall == warned


@pytest.mark.parametrize(("out", "leans"), [(20, False), (70, True)])
def test_a_part_that_leans_out_over_its_foot(out: float, leans: bool) -> None:
    """A low part with an arm. Its center of mass is beside the foot when the arm is long."""
    foot = box(20, 20, 20)
    arm = box(out, 20, 20).translate((10 + out / 2, 0, 20))
    stand = look(foot.union(box(20, 20, 20).translate((0, 0, 20))).union(arm).val()).stand
    middle = (40 * 0 + out * (10 + out / 2)) / (40 + out)
    assert stand.leans == leans
    assert stand.lean == pytest.approx(max(middle - 10, 0), abs=1e-3)
    assert stand.could_fall == leans
    assert not stand.too_tall
    assert stand.useful_brim == 5


def test_a_round_rod_on_its_side_stands_on_a_narrow_strip() -> None:
    """Nothing of it is flat, but the first layer makes a strip of 2 * sqrt(10 * 0.1) = 2 mm."""
    lying = look(rod(10, 60).val(), "x+")
    assert lying.contact == 0
    assert lying.stand.width == pytest.approx(2, abs=0.8)
    assert not lying.stand.could_fall
    pencil = rod(10, 60).union(cq.Workplane("XY").sphere(5))
    assert look(pencil.val()).stand.could_fall


# ------------------------------------------------------------------------- choosing


def view(
    area: float = 0,
    contact: float = 1000,
    size: tuple[float, ...] = (50, 50, 50),
    brim: float = 0,
) -> Overhang:
    nothing = np.zeros(0, dtype=np.int64)
    stand = Stand(area=contact, width=min(size[:2]), brim=brim, lean=0)
    return Overhang(nothing, area, contact, size[2], (size[0], size[1]), False, stand)


def test_a_long_part_may_be_turned_on_the_print_bed() -> None:
    printer = PrinterSettings(bed_mm=(200, 300, 250))
    assert printing.fits(view(size=(290, 190, 240)), printer)
    assert not printing.fits(view(size=(290, 210, 240)), printer)
    assert not printing.fits(view(size=(100, 100, 260)), printer)


def best(*options: tuple[Verdict, float, float], no_supports: bool) -> int:
    """Number of the best option. Each option is (verdict, factor / required, overhang)."""
    printer = PrinterSettings()
    ranks = [rank(view(area), printer, v, spare, no_supports) for v, spare, area in options]
    return ranks.index(min(ranks))


def test_strength_and_supports_are_weighed_together() -> None:
    strong_with = ("looks_ok", 1.5, 300.0)
    strong_without = ("looks_ok", 1.1, 0.0)
    border_without = ("borderline", 0.8, 0.0)
    weak_without = ("likely_too_weak", 0.4, 0.0)
    for asked in (True, False):
        assert best(strong_with, strong_without, no_supports=asked) == 1
        # Never a weak part only to save supports.
        assert best(strong_with, weak_without, no_supports=asked) == 0
    assert best(strong_with, border_without, no_supports=True) == 1
    assert best(strong_with, border_without, no_supports=False) == 0
    # Equal otherwise: the stronger one wins, but not for a tiny difference.
    assert best(("looks_ok", 1.1, 0), ("looks_ok", 1.6, 0), no_supports=True) == 1


def test_falling_over_decides_only_between_equal_directions() -> None:
    printer = PrinterSettings()

    def order(one: Overhang, other: Overhang, *spares: float | None) -> bool:
        """Is the first one chosen?"""
        ranks = [
            rank(v, printer, "looks_ok" if s else None, s, no_supports=False)
            for v, s in zip((one, other), spares, strict=True)
        ]
        return ranks[0] < ranks[1]

    firm, falls = view(contact=100), view(contact=1000, brim=9)
    # Equal in strength and supports: the firm one, although its foot is smaller.
    assert order(firm, falls, None, None)
    assert order(firm, falls, 1.2, 1.2)
    # Never at the cost of strength or supports.
    assert order(falls, firm, 1.6, 1.1)
    assert order(falls, view(area=200), 1.2, 1.2)
    assert order(falls, view(area=200), None, None)


def test_the_result_of_a_direction_says_that_the_part_could_fall_over() -> None:
    printer = PrinterSettings()
    assert direction_result(4, view(contact=50, brim=9), printer, None).could_fall
    assert not direction_result(4, view(contact=300), printer, None).could_fall


def test_another_direction_is_named_only_when_it_passes_too() -> None:
    printer = PrinterSettings()
    falls, firm = view(contact=50, brim=9), view(contact=300)

    def found(other: Overhang, verdict: Verdict | None) -> int | None:
        return firmer(0, [falls, other, falls], ["looks_ok", verdict, "looks_ok"], printer)

    assert found(firm, "looks_ok") == 1
    assert found(firm, None) == 1
    assert found(firm, "borderline") is None
    assert found(view(area=100), "looks_ok") is None
    assert found(view(size=(50, 50, 400)), "looks_ok") is None
    assert found(falls, "looks_ok") is None


def test_the_reason_does_not_praise_a_part_that_could_fall_over() -> None:
    views = [view(contact=78, brim=40), *[view(500)] * 5]
    text = explain(0, views, [None] * 6, [None] * 6, PrinterSettings())
    assert "lies well" not in text
    assert "does not stand firmly" in text
    assert text.count(".") == 1


def test_the_reason_is_one_sentence() -> None:
    views = [view(contact=3000), view(500), view(contact=1225), view(700), view(900), view()]
    verdicts: list[Verdict | None] = ["looks_ok"] * 6
    text = explain(2, views, verdicts, [1.1, 1.1, 1.5, 1.5, 1.0, 1.0], PrinterSettings())
    assert text.count(".") == 1
    assert "lying on its left side" in text
    assert "no supports" in text
    assert "stronger than standing as drawn" in text
    text = explain(2, views, [None] * 6, [None] * 6, PrinterSettings())
    assert text.count(".") == 1
    assert "stronger" not in text
