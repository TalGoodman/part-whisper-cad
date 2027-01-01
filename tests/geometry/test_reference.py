"""Our builds of three examples against parts that were made without our code."""

import json
from pathlib import Path

import cadquery as cq
import pytest

from part_whisper.geometry import build_part, describe
from tests.geometry.parts import example

FOLDER = Path(__file__).parents[1] / "reference"
NAMES = sorted(path.name.split(".")[0] for path in FOLDER.glob("*.expected.json"))


def reference(name: str) -> cq.Solid:
    shape = cq.importers.importStep(str(FOLDER / f"{name}.step")).solids().vals()[0]
    assert isinstance(shape, cq.Solid)
    return shape


@pytest.mark.parametrize("name", NAMES)
def test_the_example_is_the_reference_part(name: str) -> None:
    expected = json.loads((FOLDER / f"{name}.expected.json").read_text(encoding="utf-8"))
    part = build_part(example(name))
    result = describe(part)
    now = result.measurements
    assert now is not None
    assert now.volume_mm3 == pytest.approx(expected["volume_mm3"], rel=1e-4)
    assert now.area_mm2 == pytest.approx(expected["area_mm2"], rel=1e-4)
    assert now.size == pytest.approx(expected["size"], abs=1e-3)
    assert now.center_of_mass == pytest.approx(expected["center_of_mass"], abs=1e-3)
    assert now.valid
    assert now.watertight
    assert now.solid_count == 1
    assert not result.problems

    found: dict[str, list[float]] = {}
    for hole in now.holes:
        found.setdefault(hole.feature, []).append(hole.diameter)
    wanted = {
        hole["feature"]: [pytest.approx(hole["diameter"], abs=1e-3)] * hole["count"]
        for hole in expected["holes"]
    }
    assert found == wanted
    given = {name: now.parameters.get(name) for name in expected["parameters"]}
    assert given == pytest.approx(expected["parameters"], abs=1e-3)


@pytest.mark.parametrize("name", NAMES)
def test_the_reference_part_has_the_size_of_every_slider(name: str) -> None:
    """Our measuring on a solid that our code did not make. Also for sizes that were added later."""
    recipe = example(name)
    part = build_part(recipe)
    part.solid = reference(name)
    now = describe(part).measurements
    assert now is not None
    wanted = {slider.id: slider.value for slider in recipe.parameters if slider.measure is not None}
    assert now.parameters == pytest.approx(wanted, abs=1e-3)


@pytest.mark.parametrize("name", NAMES)
def test_no_material_lies_outside_the_reference_part(name: str) -> None:
    """Two parts can have the same volume and still differ. Their difference must be empty."""
    shape = reference(name)
    ours = build_part(example(name)).solid
    for one, other in ((ours, shape), (shape, ours)):
        assert abs(one.cut(other).Volume()) < 1e-3
