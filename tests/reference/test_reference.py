"""The reference files must match their hand-calculated values."""

import json
from pathlib import Path

import cadquery as cq
import pytest
import trimesh

HERE = Path(__file__).parent
NAMES = sorted(path.name.split(".")[0] for path in HERE.glob("*.expected.json"))


@pytest.mark.parametrize("name", NAMES)
def test_step_and_stl_match_the_calculated_part(name: str) -> None:
    expected = json.loads((HERE / f"{name}.expected.json").read_text(encoding="utf-8"))
    solid = cq.importers.importStep(str(HERE / f"{name}.step")).solids().vals()
    assert len(solid) == 1
    shape = solid[0]
    assert isinstance(shape, cq.Shape)
    assert shape.isValid()
    assert shape.Volume() == pytest.approx(expected["volume_mm3"], rel=1e-5)
    box = shape.BoundingBox()
    assert (box.xlen, box.ylen, box.zlen) == pytest.approx(expected["size"], abs=1e-3)

    mesh = trimesh.load_mesh(HERE / f"{name}.stl")
    assert mesh.is_watertight
    assert mesh.volume == pytest.approx(expected["volume_mm3"], rel=0.01)
