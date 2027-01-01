"""Held and loaded faces that lie flush with another feature, from the recipe to the verdict."""

from __future__ import annotations

import base64
from typing import Any

import numpy as np
import pytest

from part_whisper.checks import run_checks
from part_whisper.checks.fem import Mesher, SizeRule
from part_whisper.checks.lighter import _keeps_faces, held_wall
from part_whisper.checks.run import CouldNotCheck, own_faces, stress_case
from part_whisper.checks.solid import find_zones, match_faces, read_surface
from part_whisper.contracts import CheckSettings, StressResult, SurfaceMesh
from part_whisper.export.files import step_file, stl_file
from part_whisper.geometry import FaceError, areas, describe, separate_faces, triangulate
from part_whisper.geometry.areas import SeparatedPart
from part_whisper.geometry.build import TrackedPart, build_part
from tests.geometry.parts import EXAMPLE_NAMES, built, example

FOOT = {"id": "foot", "type": "block", "size": [30, 30, 20]}
ARM = {"id": "arm", "type": "block", "size": [90, 20, 6], "at": [60, 0, 0]}
DOWN, UP = (0, 0, -1), (0, 0, 1)


def loaded(
    *features: dict[str, Any],
    fixed: list[str],
    load: list[str],
    force: float = 30,
    direction: tuple[float, float, float] = DOWN,
    area: str = "whole_face",
) -> TrackedPart:
    wanted = {"force_n": force, "direction": list(direction), "area": area, "source": "user"}
    return built(
        *features,
        faces={"fixed": fixed, "load": load},
        requirements={"material": "PLA", "load": wanted},
    )


def foot_and_arm(above: float = 0.0, **more: Any) -> TrackedPart:
    """An arm that sticks out of a foot, `above` the underside."""
    arm = {**ARM, "at": [60, 0, above]}
    return loaded(FOOT, arm, fixed=["foot.bottom"], load=["arm.right"], **more)


def plate_and_arm(below: float = 0.0) -> TrackedPart:
    """A short arm on an upright plate, `below` its upper end."""
    plate = {"id": "plate", "type": "block", "size": [200, 10, 60]}
    arm = {"id": "arm", "type": "block", "size": [12, 40, 8], "at": [0, -25, 52 - below]}
    fixed, load = ["plate.back"], ["arm.top"]
    return loaded(plate, arm, fixed=fixed, load=load, force=110, area="outer_third")


def strength(part: TrackedPart) -> StressResult:
    return run_checks(part, CheckSettings(), lambda share, text: None).stress


def area(part: Any, name: str) -> float:
    return sum(piece.Area() for piece in part.named_faces[name])


def view(part: TrackedPart) -> SurfaceMesh:
    mesh = describe(part).mesh
    assert mesh is not None
    return mesh


def marked(mesh: SurfaceMesh, name: str) -> float:
    """Area that the 3D view shows under a name."""
    points = np.frombuffer(base64.b64decode(mesh.positions), "<f4").reshape(-1, 3)
    corners = points[np.frombuffer(base64.b64decode(mesh.indices), "<u4").reshape(-1, 3)]
    across = np.cross(corners[:, 1] - corners[:, 0], corners[:, 2] - corners[:, 0])
    owners = np.frombuffer(base64.b64decode(mesh.triangle_faces), "<u2")
    wanted = [number for number, text in enumerate(mesh.face_names) if text == name]
    return float(np.linalg.norm(across[np.isin(owners, wanted)], axis=1).sum() / 2)


# ------------------------------------------------------------------- from recipe to verdict


@pytest.mark.slow
def test_a_held_face_does_not_grow_over_a_flush_arm() -> None:
    # By hand: the arm is 90 mm long, 20 mm wide and 6 mm high, with 30 N at its end.
    # Bending moment 30 N x 90 mm = 2700 Nmm, resistance 20 x 6 x 6 / 6 = 120 mm3: 22.5 MPa.
    # When the underside of the arm was held as well, the result was less than 2 MPa.
    results = {above: strength(foot_and_arm(above)) for above in (0.0, 0.01, 1.0)}
    for above, result in results.items():
        assert result.verdict == "likely_too_weak", above
        assert result.judged_stress == pytest.approx(22.5, rel=0.1), above


@pytest.mark.slow
def test_a_loaded_face_does_not_grow_over_a_flush_plate() -> None:
    # By hand: the load lies on the outer third of a 40 mm long arm, so its middle is 33.3 mm away
    # from the plate. 110 N x 33.3 mm = 3667 Nmm, resistance 12 x 8 x 8 / 6 = 128 mm3: 28.6 MPa.
    # When the load lay on the top of the plate as well, the result was about a third of this.
    results = {below: strength(plate_and_arm(below)) for below in (0.0, 0.01, 1.0)}
    for below, result in results.items():
        assert result.verdict == "likely_too_weak", below
        assert result.judged_stress == pytest.approx(28.6, rel=0.1), below


def test_an_area_that_is_not_clear_gives_no_number(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(areas, "_same_shape", lambda solid, before: False)
    part = foot_and_arm()
    with pytest.raises(FaceError, match="not clear where the held or loaded area ends"):
        separate_faces(part)
    result = strength(part)
    assert result.verdict == "could_not_check"
    assert result.safety_factor is None
    assert "not clear where the held or loaded area ends" in (result.reason or "")
    assert view(part).triangle_count > 0  # the part itself can still be shown


# ------------------------------------------------------------------- the areas


def test_only_the_area_of_the_named_feature_counts() -> None:
    part = foot_and_arm()
    assert area(part, "foot.bottom") == pytest.approx(2700)
    own = separate_faces(part)
    assert area(own, "foot.bottom") == pytest.approx(900)
    assert area(own, "arm.bottom") == pytest.approx(1800)
    assert own.solid.isValid()
    assert own.solid.Volume() == pytest.approx(part.solid.Volume())
    own = separate_faces(plate_and_arm())
    assert area(own, "arm.top") == pytest.approx(480)
    assert area(own, "plate.top") == pytest.approx(2000)


def test_a_part_without_flush_faces_stays_as_it_is() -> None:
    part = foot_and_arm(1)
    assert separate_faces(part) is part
    part = built(FOOT, ARM)  # neither held nor loaded
    assert separate_faces(part) is part


def test_a_part_that_was_changed_later_is_divided_again() -> None:
    part = foot_and_arm()
    first = separate_faces(part)
    assert separate_faces(part).solid is first.solid
    hole = {"id": "h", "type": "hole", "on": "foot.top", "diameter": 6}
    other = loaded(FOOT, ARM, hole, fixed=["foot.bottom"], load=["arm.right"])
    part.solid, part.named_faces = other.solid, {"foot.bottom": other.named_faces["foot.bottom"]}
    assert area(separate_faces(part), "foot.bottom") == pytest.approx(900 - np.pi * 9)


def test_all_copies_of_a_pattern_keep_their_own_area() -> None:
    plate = {"id": "plate", "type": "block", "size": [100, 60, 5]}
    pad = {"id": "pad", "type": "block", "size": [10, 10, 5], "at": [-55, -20, 0]}
    row = {"id": "row", "type": "linear_pattern", "of": ["pad"], "axis": "y", "spacing": 20}
    part = loaded(plate, pad, {**row, "count": 3}, fixed=["pad.bottom"], load=["plate.right"])
    own = separate_faces(part)
    assert len(part.named_faces["pad.bottom"]) == 1
    assert [piece.Area() for piece in own.named_faces["pad.bottom"]] == pytest.approx([100] * 3)


def test_a_hole_across_the_border_is_left_out() -> None:
    hole = {"id": "h", "type": "hole", "on": "arm.top", "diameter": 8, "at": [[-45, 0]]}
    part = loaded(FOOT, ARM, hole, fixed=["foot.bottom"], load=["arm.right"])
    own = separate_faces(part)
    assert area(part, "foot.bottom") == pytest.approx(2700 - np.pi * 16)
    assert area(own, "foot.bottom") == pytest.approx(900 - np.pi * 8)
    assert area(own, "arm.bottom") == pytest.approx(1800 - np.pi * 8)


def test_round_faces_are_divided_too() -> None:
    low = {"id": "low", "type": "cylinder", "diameter": 20, "length": 20}
    high = {"id": "high", "type": "cylinder", "diameter": 20, "length": 60, "at": [0, 0, 20]}
    own = separate_faces(loaded(low, high, fixed=["low.side"], load=["high.top"]))
    assert area(own, "low.side") == pytest.approx(np.pi * 20 * 20)
    assert area(own, "high.side") == pytest.approx(np.pi * 20 * 60)


def test_held_and_loaded_areas_in_one_plane() -> None:
    settings = CheckSettings()

    def case(arm: dict[str, Any]) -> Any:
        part = own_faces(
            loaded(FOOT, arm, fixed=["foot.bottom"], load=["arm.bottom"], direction=UP)
        )
        return stress_case(part, read_surface(part.solid), settings)

    assert case(ARM) is not None
    with pytest.raises(CouldNotCheck, match="A part of the area where the load pulls"):
        case({**ARM, "size": [100, 20, 6]})
    with pytest.raises(CouldNotCheck, match="the same face that is held"):
        case({**ARM, "size": [10, 10, 30], "at": [0, 0, 0]})


# ------------------------------------------------------------------- what uses the areas


def test_the_view_marks_what_is_calculated() -> None:
    part = foot_and_arm()
    mesh = view(part)
    assert marked(mesh, "foot.bottom") == pytest.approx(900, rel=1e-4)
    assert marked(mesh, "arm.bottom") == pytest.approx(1800, rel=1e-4)
    assert mesh.triangle_count == len(triangulate(part).triangles)

    # The part is shown without a line where the held area ends.
    lines = np.frombuffer(base64.b64decode(mesh.edges), "<f4").reshape(-1, 2, 3)
    middle = lines.mean(axis=1)
    border = (np.abs(middle[:, 0] - 15) < 0.01) & (np.abs(middle[:, 2]) < 0.01)
    assert not (border & (np.abs(middle[:, 1]) < 9.9)).any()


def test_exports_are_made_from_the_undivided_part() -> None:
    part = foot_and_arm()
    plain = built(FOOT, ARM)
    describe(part)
    assert len(part.solid.Faces()) == len(plain.solid.Faces()) == 10
    assert stl_file(part) == stl_file(plain)
    assert step_file(part).count(b"ADVANCED_FACE") == 10


def test_a_border_inside_a_flat_face_is_no_sharp_edge_unless_it_is_held() -> None:
    def borders(part: TrackedPart, role: str) -> list[str]:
        own = separate_faces(part)
        surface = read_surface(own.solid)
        numbers = match_faces(own.solid, own.named_faces)
        held = [i for name in part.recipe.faces.fixed for i in numbers[name]]
        one = set(numbers[role])
        normals = [np.array(piece.normalAt().toTuple()) for piece in surface.faces]
        return [
            zone.kind
            for zone in find_zones(own.solid, surface, held)
            if one & set(zone.faces) and normals[zone.faces[0]] @ normals[zone.faces[1]] > 0.99
        ]

    assert borders(plate_and_arm(), "arm.top") == []
    assert borders(foot_and_arm(), "foot.bottom") == ["held_edge"]


def test_a_round_area_and_the_ring_around_it_are_not_mixed_up() -> None:
    """Both have the same middle and the same area."""
    disc = {"id": "disc", "type": "cylinder", "diameter": 20, "length": 9}
    ring = {"id": "ring", "type": "cylinder", "diameter": 20 * 2**0.5, "length": 4}
    own = separate_faces(loaded(disc, ring, fixed=["disc.bottom"], load=["ring.side"]))
    assert area(own, "disc.bottom") == pytest.approx(np.pi * 100)
    surface = read_surface(own.solid)
    mesh = Mesher(own.solid, surface).mesh(SizeRule(3.0, np.zeros((0, 3)), np.zeros(0)))
    (number,) = match_faces(own.solid, own.named_faces)["disc.bottom"]
    nodes = np.asarray(mesh.mesh.facets)[:, mesh.facets[mesh.facet_face == number]]
    away = np.linalg.norm(mesh.mesh.p[:2, nodes.reshape(-1)], axis=0)
    assert away.max() == pytest.approx(10, abs=1e-6)


def test_the_search_for_a_lighter_part_looks_at_the_held_area_only() -> None:
    own = own_faces(foot_and_arm())
    assert held_wall(own, read_surface(own.solid)) == pytest.approx(20, abs=0.1)
    # A hole of 20 mm2 is 2% of the held face, but less than 1% of the joined face.
    hole = {"id": "h", "type": "hole", "on": "foot.top", "diameter": 5}
    drilled = loaded(FOOT, ARM, hole, fixed=["foot.bottom"], load=["arm.right"])
    assert not _keeps_faces(own_faces(drilled), own)


def test_examples_with_a_joined_face() -> None:
    """Only the phone stand has one: the cable opening goes on in the plane of the rest."""
    divided = []
    for name in EXAMPLE_NAMES:
        part = build_part(example(name))
        own = separate_faces(part)
        if isinstance(own, SeparatedPart):
            divided.append(name)
            assert own.solid.Volume() == pytest.approx(part.solid.Volume())
            assert area(part, "body.edge_6") == pytest.approx(6190, abs=1)
            assert area(own, "body.edge_6") == pytest.approx(5659, abs=1)
    assert divided == ["phone_stand"]
