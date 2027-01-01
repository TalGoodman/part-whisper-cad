"""Files for the user: read back, and compared with the solid they came from."""

import io
import json
import re
import subprocess
import sys
from pathlib import Path
from typing import Any

import cadquery as cq
import numpy as np
import pytest
import trimesh

from part_whisper.export import export_part
from part_whisper.export.files import one_line
from part_whisper.export.script import script_text
from part_whisper.geometry import build_part
from part_whisper.geometry.measure import outer_box
from part_whisper.recipe.schema import Recipe
from tests.geometry.parts import BLOCK, EXAMPLE_NAMES, built, example, recipe, slider


def run_script(text: str) -> cq.Solid:
    """Runs an exported script the way CQ-editor does, and returns its part."""
    shown: list[cq.Solid] = []
    names: dict[str, Any] = {"__name__": "__cq_main__", "show_object": shown.append}
    exec(compile(text, "part.py", "exec"), names)  # noqa: S102 - written by our own code
    assert len(shown) == 1
    return shown[0]


def same_solid(one: cq.Shape, other: cq.Shape, close: float = 1e-9) -> None:
    assert one.isValid()
    assert one.Volume() == pytest.approx(other.Volume(), rel=close)
    assert one.Area() == pytest.approx(other.Area(), rel=close)
    assert one.Center().toTuple() == pytest.approx(other.Center().toTuple(), abs=1e-6)
    assert len(one.Faces()) == len(other.Faces())


@pytest.mark.parametrize("name", EXAMPLE_NAMES)
def test_all_files_of_an_example(name: str, tmp_path: Path) -> None:
    part = build_part(example(name))

    path = tmp_path / "part.step"
    path.write_bytes(export_part(part, "step"))
    solids = cq.importers.importStep(str(path)).solids().vals()
    assert len(solids) == 1
    assert isinstance(solids[0], cq.Shape)
    same_solid(solids[0], part.solid, close=1e-6)

    mesh = trimesh.load_mesh(io.BytesIO(export_part(part, "stl")), file_type="stl")
    assert mesh.is_watertight
    assert mesh.is_winding_consistent
    assert mesh.volume == pytest.approx(part.solid.Volume(), rel=1e-3)
    low, high = outer_box(part.solid)
    assert mesh.extents == pytest.approx((high - low).toTuple(), abs=0.05)

    same_solid(run_script(export_part(part, "script").decode("utf-8")), part.solid)


def test_the_script_runs_alone(tmp_path: Path) -> None:
    """As the user runs it: a file in an empty folder, without PartWhisper."""
    part = build_part(example("hook"))
    script = tmp_path / "hook.py"
    script.write_bytes(export_part(part, "script"))
    block = "import sys; sys.modules['part_whisper'] = None; import runpy; "
    command = block + "runpy.run_path('hook.py', run_name='__main__')"
    done = subprocess.run(
        [sys.executable, "-I", "-c", command],
        cwd=tmp_path,
        capture_output=True,
        text=True,
        timeout=120,
        check=False,
    )
    assert done.returncode == 0, done.stderr
    assert "Saved" in done.stdout
    solids = cq.importers.importStep(str(next(tmp_path.glob("*.step")))).solids().vals()
    assert isinstance(solids[0], cq.Shape)
    same_solid(solids[0], part.solid, close=1e-6)
    mesh = trimesh.load_mesh(next(tmp_path.glob("*.stl")))
    assert mesh.volume == pytest.approx(part.solid.Volume(), rel=1e-2)


def test_the_script_only_needs_cadquery() -> None:
    for name in EXAMPLE_NAMES:
        text = script_text(example(name))
        assert "part_whisper" not in text
        modules = set(re.findall(r"^(?:from|import) ([A-Za-z_]+)", text, re.MULTILINE))
        assert modules <= {"__future__", "math", "collections", "functools", "typing"} | {
            "cadquery",
            "OCP",
        }


def test_a_script_with_every_feature_type() -> None:
    features: list[dict[str, Any]] = [
        {"id": "body", "type": "profile", "shape": "u", "width": "w", "depth": 50}
        | {"height": 30, "thickness": "w / 15"},
        {"id": "edges", "type": "fillet", "radius": 1.5}
        | {"edges": [{"kind": "between", "faces": ["body.bottom", "body.left"]}]},
        {"id": "pad", "type": "extrude", "plane": "xy", "length": 3, "offset": 4}
        | {
            "outline": {
                "start": [-8, -8],
                "segments": [
                    {"kind": "line", "to": [8, -8]},
                    {"kind": "arc", "via": ["4 + 8", 0], "to": [8, 8]},
                    {"kind": "line", "to": [-8, 8]},
                ],
            }
        },
        {"id": "ring", "type": "revolve", "operation": "cut"}
        | {
            "outline": {
                "start": [3, 6],
                "segments": [{"kind": "line", "to": p} for p in [[5, 6], [5, 9], [3, 9]]],
            }
        },
        {"id": "rod", "type": "cylinder", "diameter": 6, "length": 5, "axis": "x"}
        | {"at": [-32, 0, 10]},
        {"id": "block", "type": "block", "size": [4, 4, 4], "at": [32, 0, 10]},
        {"id": "hole", "type": "hole", "on": "body.left", "diameter": 3, "at": [[15, 5]]}
        | {"depth": "w / 15 + 1", "style": "countersunk", "head_diameter": 6},
        {"id": "slot", "type": "slot", "on": "body.right", "length": 12, "width": 3}
        | {"at": [[-15, 5]], "angle": 30, "depth": 2},
        {"id": "pocket", "type": "pocket", "on": "body.bottom", "size": [10, 6], "depth": 1}
        | {"corner_radius": 1, "at": [[18, 15]]},
        {"id": "boss", "type": "boss", "on": "body.inner_floor", "diameter": 5, "height": 6}
        | {"hole_diameter": 2, "at": [[-18, -15]]},
        {"id": "rib", "type": "rib", "between": ["body.inner_floor", "body.inner_left"]}
        | {"legs": [6, 8], "thickness": 2, "offset": 12},
        {"id": "bevel", "type": "chamfer", "size": 0.5}
        | {"edges": [{"kind": "around", "face": "boss.top"}]},
        {"id": "row", "type": "linear_pattern", "of": ["boss", "bevel"], "axis": "x"}
        | {"count": 2, "spacing": 36},
        {"id": "ears", "type": "mirror", "of": ["pocket"], "plane": "xz"},
        {"id": "turned", "type": "circular_pattern", "of": ["block"], "count": 2},
    ]
    part = built(*features, sliders=[slider("w", 60)])
    assert not [problem for problem in part.problems if problem.code != "no_effect"]
    same_solid(run_script(export_part(part, "script").decode()), part.solid)

    hollow = {"id": "shell", "type": "hollow", "wall": 2, "open": ["body.top"]}
    part = built(BLOCK, hollow)
    same_solid(run_script(export_part(part, "script").decode()), part.solid)


def test_the_script_shortens_a_rib_like_the_app() -> None:
    corner = {"id": "l", "type": "profile", "shape": "l", "width": 30, "depth": 40, "height": 40}
    rib = {"id": "r", "type": "rib", "between": ["l.inner_floor", "l.inner_wall"]}
    part = built(
        {**corner, "thickness": 4},
        {**rib, "legs": [60, "w"], "thickness": 3},
        sliders=[slider("w", 50)],
    )
    same_solid(run_script(export_part(part, "script").decode()), part.solid)


def test_a_slider_of_the_script_changes_the_part() -> None:
    text = export_part(build_part(example("wall_bracket")), "script").decode()
    assert "\nwidth = 60  # " in text
    wider = run_script(text.replace("\nwidth = 60  # ", "\nwidth = 80  # "))
    same_solid(wider, build_part(example("wall_bracket", width=80)).solid)


def test_slider_names_that_python_uses_itself() -> None:
    sliders = [slider(name, 20) for name in ("len", "lambda", "part", "cq", "max_", "len_")]
    part = built(
        {**BLOCK, "size": ["len + lambda", "part + max_ - cq", "max(len_, 1)"]}, sliders=sliders
    )
    same_solid(run_script(export_part(part, "script").decode()), part.solid)


HOSTILE = [
    "part\nimport os; os.system('x')",
    "part\r\n__import__('os')",
    "a\u2028b = 1\u2029c = 2\x85d = 3\x0be = 4\x0cf = 5",
    '"""\nraise SystemExit\n"""',
    "\x00 \x1b[31m \u202e tricks \u2066",
    "coding: latin-1",
    "\\\nraise SystemExit",
]


@pytest.mark.parametrize("text", HOSTILE)
def test_text_of_the_user_stays_in_comments(text: str) -> None:
    line = one_line(text)
    assert len(line.splitlines()) <= 1
    assert line.isprintable()
    data = recipe(BLOCK, sliders=[slider("a", 1)])
    data |= {"name": f"x {text}"[:80], "summary": f"x {text}"}
    data["parameters"][0]["label"] = f"x {text}"[:80]
    part = build_part(Recipe.model_validate(data))
    script = export_part(part, "script")
    assert b"coding" not in b"\n".join(script.splitlines()[:2])
    lines = script.decode("utf-8").splitlines()
    code = [line.split("  # ")[0] for line in lines if not line.startswith("#")]
    assert not any("raise SystemExit" in line or "import os" in line for line in code)
    same_solid(run_script(script.decode()), part.solid)
    assert export_part(part, "step").startswith(b"ISO-10303-21;")


def test_files_hold_no_paths_and_no_names_of_people() -> None:
    part = build_part(example("spacer"))
    text = export_part(part, "step").decode("ascii")
    assert "'PartWhisper'" in text
    assert not re.search(r"[A-Za-z]:\\|/home/|/Users/|temp", text, re.IGNORECASE)
    assert export_part(part, "stl")[:80].strip() == b"PartWhisper, lengths in millimeters"


def test_the_same_part_gives_the_same_files() -> None:
    part = build_part(example("spacer"))
    for kind in ("stl", "script"):
        assert export_part(part, kind) == export_part(part, kind)
    first, second = (export_part(part, "step").split(b"DATA;")[1] for _ in range(2))
    assert first == second


def test_stl_normals_point_outward() -> None:
    data = export_part(built(BLOCK), "stl")
    kind = np.dtype([("normal", "<f4", (3,)), ("corners", "<f4", (3, 3)), ("extra", "<u2")])
    triangles = np.frombuffer(data[84:], dtype=kind)
    assert len(triangles) == int.from_bytes(data[80:84], "little") == 12
    outward = triangles["corners"].mean(axis=1) - np.array([0, 0, 10])
    assert ((triangles["normal"] * outward).sum(axis=1) > 0).all()


def test_an_unknown_kind_is_refused() -> None:
    kind: Any = "exe"
    with pytest.raises(ValueError, match="exe"):
        export_part(built(BLOCK), kind)


def test_examples_can_be_read(tmp_path: Path) -> None:
    """The name of the part gets into the STEP file without special letters."""
    data = json.loads(json.dumps(recipe(BLOCK))) | {"name": "Träger für 'Anna' №5"}
    text = export_part(build_part(Recipe.model_validate(data)), "step").decode("ascii")
    assert "PRODUCT('Trager_fur_Anna_No5'" in text
