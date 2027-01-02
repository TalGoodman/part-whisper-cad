"""The stress calculation against textbook formulas. The sources are in docs/ENGINEERING.md."""

from __future__ import annotations

import base64
import dataclasses
from typing import Any

import cadquery as cq
import numpy as np
import pytest

from part_whisper.checks import fem, run_checks
from part_whisper.checks.materials import MATERIALS
from part_whisper.checks.solid import read_surface
from part_whisper.contracts import CheckSettings, ChecksResult
from tests.checks.parts import (
    BuiltPart,
    block,
    block_faces,
    bracket,
    built,
    reference_solid,
    simple_recipe,
)

BEAM = (100.0, 20.0, 10.0)


def check(part: BuiltPart, **settings: Any) -> ChecksResult:
    return run_checks(part, CheckSettings(**settings), lambda share, text: None)


def beam(
    solid: Any = None,
    force: float = 50,
    direction: tuple[float, float, float] = (0, 0, -1),
    material: str = "PLA",
) -> BuiltPart:
    load = {
        "force_n": force,
        "direction": list(direction),
        "area": "whole_face",
        "constant": False,
    }
    recipe = simple_recipe("Beam", BEAM, load=load, material=material)
    faces = {
        name: pick for name, pick in block_faces(BEAM).items() if name[5:] in ("left", "right")
    }
    return built(recipe, solid or block(BEAM).val(), faces)


@pytest.fixture
def stiffness_2000(monkeypatch: pytest.MonkeyPatch) -> None:
    """The stiffness that the build prompt gives for the beam."""
    monkeypatch.setitem(MATERIALS, "PLA", dataclasses.replace(MATERIALS["PLA"], stiffness=2000))


@pytest.mark.usefixtures("stiffness_2000")
def test_beam_matches_the_formula() -> None:
    """F L^3 / (3 E I) = 5.0 mm, and F L c / I = 15 MPa at the fixed end."""
    stress = check(beam()).stress
    assert stress.load_n == pytest.approx(50)
    assert stress.max_bending_mm == pytest.approx(5.0, rel=0.03)
    assert stress.judged_stress == pytest.approx(15.0, rel=0.10)
    assert not stress.uncertain
    # The weakest spot is at the fixed end, at the top or the bottom.
    assert stress.weak_spot is not None
    x, _, z = stress.weak_spot.position
    assert x < -45
    assert min(abs(z), abs(z - 10)) < 0.5


@pytest.mark.usefixtures("stiffness_2000")
def test_double_load_gives_double_stress() -> None:
    one, two = (check(beam(force=force)).stress for force in (20, 40))
    for name, times in (("judged_stress", 2), ("max_bending_mm", 2), ("safety_factor", 0.5)):
        assert getattr(two, name) == pytest.approx(times * getattr(one, name), rel=1e-3)


def test_plate_with_a_hole_matches_the_textbook() -> None:
    """Heywood: K = (2 + (1 - d/W)^3) / (1 - d/W) for a pulled plate, here 3.23."""
    size = (100.0, 40.0, 5.0)
    plate = block(size).faces(">Z").workplane(origin=(0, 0, 0)).hole(10)
    load = {"force_n": 1000, "direction": [1, 0, 0], "area": "whole_face", "constant": False}
    recipe = simple_recipe("Plate", size, load=load, material="S235")
    faces = {
        name: pick for name, pick in block_faces(size).items() if name[5:] in ("left", "right")
    }
    stress = check(built(recipe, plate.val(), faces)).stress
    share = 1 - 10 / 40
    expected = 1000 / (40 * 5) * (2 + share**3) / share
    assert stress.judged_stress == pytest.approx(expected, rel=0.05)
    assert stress.weak_spot is not None
    x, y, _ = stress.weak_spot.position
    assert abs(x) < 1
    assert abs(y) == pytest.approx(5, abs=0.2)


# ---------------------------------------------- weak places next to the edge that is held

WIDE = 0.85
"""Next to the held face the part can't get narrower. This alone lowers the comparison stress of a
bent plate to sqrt(1 - v + v^2) = 0.89 of the beam formula (v = 0.3)."""


def groove(x: float, width: float, left: float) -> Any:
    """The beam with a groove from above that leaves `left` mm of its 10 mm."""
    cut = cq.Workplane("XY").box(width, 30, 20, centered=(False, True, False))
    return block(BEAM).cut(cut.translate((x, 0, left))).val()


@pytest.mark.parametrize("gap", [0.5, 1.0, 2.0])
def test_a_groove_close_to_the_held_face_is_not_hidden(gap: float) -> None:
    """Only 5 of 10 mm are left, `gap` mm away from the held face, inside the left-out zones.

    The formula gives F * arm * 6 / (b h^2) for the thin place. The rule may not show less.
    """
    stress = check(beam(groove(-50 + gap, 3, 5), material="S235")).stress
    arm = 100 - gap - 1.5
    expected = 50 * arm * 6 / (20 * 5**2)
    assert stress.judged_stress is not None
    assert stress.judged_stress > WIDE * expected
    assert stress.judged_stress < 2.0 * expected
    assert stress.weak_spot is not None
    assert stress.weak_spot.position[0] < -50 + gap + 5


def test_a_groove_that_starts_at_the_held_face_is_not_hidden() -> None:
    """The held face itself is only 5 mm high, and the part gets thicker after 3 mm."""
    solid = groove(-50, 3, 5)
    stress = check(beam(solid, material="S235")).stress
    expected = 50 * 97 * 6 / (20 * 5**2)
    assert stress.judged_stress is not None
    assert WIDE * expected < stress.judged_stress < 2.0 * expected


def test_notches_from_both_sides_are_not_hidden() -> None:
    """Two narrow notches leave 4 mm in the middle, 1 mm from the held face."""
    solid = cq.Workplane(obj=groove(-49, 1, 7)).cut(
        cq.Workplane("XY").box(1, 30, 3, centered=(False, True, False)).translate((-49, 0, 0))
    )
    stress = check(beam(solid.val(), material="S235")).stress
    expected = 50 * 98.5 * 6 / (20 * 4**2)
    assert stress.judged_stress is not None
    assert stress.judged_stress > WIDE * expected


def test_a_pulled_neck_at_the_held_face_is_not_hidden() -> None:
    """A narrow neck of 6 x 10 mm and 2 mm length holds the whole part."""
    side = cq.Workplane("XY").box(2, 7, 30, centered=(False, True, False))
    solid = block(BEAM).cut(side.translate((-50, 6.5, 0))).cut(side.translate((-50, -6.5, 0)))
    stress = check(beam(solid.val(), 300, (1, 0, 0), "S235")).stress
    assert stress.judged_stress is not None
    assert stress.judged_stress > 0.9 * 300 / (6 * 10)
    assert stress.judged_stress < 2.5 * 300 / (6 * 10)


# -------------------------------------------------------------------- thin walls that buckle


def test_a_pressed_column_gives_way_at_the_load_of_euler() -> None:
    """pi^2 E I / (4 L^2) for a column that is held at one end only."""
    size = (100.0, 20.0, 3.0)
    load = {"force_n": 10, "direction": [-1, 0, 0], "area": "whole_face", "constant": False}
    recipe = simple_recipe("Column", size, load=load)
    faces = {
        name: pick for name, pick in block_faces(size).items() if name[5:] in ("left", "right")
    }
    stress = check(built(recipe, block(size).val(), faces)).stress
    data = MATERIALS["PLA"]
    expected = np.pi**2 * data.stiffness * (20 * 3**3 / 12) / (4 * 100**2) / 10
    assert stress.safety_factor == pytest.approx(expected, rel=0.04)
    # The material alone could take more than thirty times as much.
    assert stress.strength is not None
    assert stress.judged_stress is not None
    assert stress.strength / stress.judged_stress > 60
    assert stress.verdict == "borderline"
    assert stress.weak_spot is not None
    assert "buckles" in stress.weak_spot.sentence
    assert not any("buckling" in text for text in stress.not_checked)


def test_a_pulled_strip_does_not_buckle() -> None:
    size = (100.0, 20.0, 3.0)
    load = {"force_n": 10, "direction": [1, 0, 0], "area": "whole_face", "constant": False}
    recipe = simple_recipe("Strip", size, load=load)
    faces = {
        name: pick for name, pick in block_faces(size).items() if name[5:] in ("left", "right")
    }
    stress = check(built(recipe, block(size).val(), faces)).stress
    assert stress.verdict == "looks_ok"
    assert stress.weak_spot is not None
    assert "buckles" not in stress.weak_spot.sentence


# ------------------------------------------------------------------------------ the picture


def read(text: str, kind: str) -> Any:
    return np.frombuffer(base64.b64decode(text), dtype=kind)


@pytest.mark.slow
def test_the_bracket_gives_a_complete_picture() -> None:
    result = check(bracket())
    stress = result.stress
    assert stress.verdict == "looks_ok"
    field = stress.field
    assert field is not None
    positions = read(field.positions, "<f4").reshape(-1, 3)
    triangles = read(field.indices, "<u4").reshape(-1, 3)
    values, moved = read(field.stress, "<f4"), read(field.displacement, "<f4").reshape(-1, 3)
    excluded = read(field.excluded, "u1")
    assert len(positions) == len(values) == len(moved) == len(excluded) == field.vertex_count
    assert len(triangles) == field.triangle_count
    assert triangles.max() == field.vertex_count - 1

    # The surface is closed, faces outward, and encloses the volume of the part.
    a, b, c = (positions[triangles[:, i]].astype(float) for i in range(3))
    volume = (a * np.cross(b, c)).sum() / 6
    assert volume == pytest.approx(34835, rel=0.01)

    assert np.linalg.norm(moved, axis=1).max() == pytest.approx(stress.max_bending_mm, rel=1e-3)
    assert stress.peak_stress == pytest.approx(values.max(), rel=0.01)
    assert stress.strength is not None
    assert stress.judged_stress is not None
    assert stress.safety_factor == pytest.approx(stress.strength / stress.judged_stress, rel=1e-3)
    assert set(np.unique(excluded)) == {0, 1}
    assert 0.02 < excluded.mean() < 0.6
    # Drawn as it is suggested, the bending is easy to see but not absurd.
    shown = (stress.max_bending_mm or 0) * field.suggested_exaggeration
    assert 2 < shown < 15


def test_drawing_a_part_first_does_not_change_the_result() -> None:
    """Triangles of the 3D view stay on the shape. They must not reach the mesh generator."""
    meshes: list[np.ndarray] = []
    for drawn in (False, True):
        solid = reference_solid("wall_bracket")
        if drawn:
            solid.tessellate(0.1, 0.5)
        rule = fem.SizeRule(5.0, np.zeros((0, 3)), np.zeros(0))
        meshes.append(np.asarray(fem.Mesher(solid, read_surface(solid)).mesh(rule).mesh.p))
    assert meshes[0].shape == meshes[1].shape
    assert np.allclose(meshes[0], meshes[1])
