"""The 3MF file: read back with another reader, and compared with the solid and the print check."""

from __future__ import annotations

import io
import re
import zipfile
from dataclasses import dataclass
from xml.etree import ElementTree

import numpy as np
import pytest
import trimesh

from part_whisper.built_part import BuiltPart
from part_whisper.checks import run_checks
from part_whisper.checks.printing import DIRECTIONS
from part_whisper.checks.words import not_checked
from part_whisper.contracts import CheckSettings, PrintDirection, PrintResult
from part_whisper.export import ExportError, export_part
from part_whisper.export.files import one_line
from part_whisper.export.threemf import CORE, CURA, INFILL
from part_whisper.geometry import build_part
from part_whisper.geometry.measure import outer_box
from part_whisper.recipe.schema import Recipe
from tests.export.test_export import HOSTILE
from tests.geometry.parts import BLOCK, EXAMPLE_NAMES, built, example, recipe

MODEL = "3D/3dmodel.model"
PRUSA = "Metadata/Slic3r_PE_model.config"
NUMBER = r"[-+]?([0-9]+(\.[0-9]+)?|\.[0-9]+)([eE][-+]?[0-9]+)?"
INDEX = r"[0-9]+"
WELL_KNOWN = {"Title", "Designer", "Description", "Copyright", "LicenseTerms", "Rating"} | {
    "CreationDate",
    "ModificationDate",
    "Application",
}
RULES: dict[str, tuple[dict[str, str], dict[str, str], list[str]]] = {
    # Element: needed attributes, allowed attributes, children in their order
    "model": (
        {},
        {"unit": "millimeter", "{http://www.w3.org/XML/1998/namespace}lang": r"[a-zA-Z-]+"},
        ["metadata", "resources", "build"],
    ),
    "metadata": ({"name": r"[\w:]+"}, {"preserve": r"[01]", "type": r".+"}, []),
    "resources": ({}, {}, ["object"]),
    "object": ({"id": r"[1-9][0-9]*"}, {"type": "model", "name": ".*"}, ["metadatagroup", "mesh"]),
    "metadatagroup": ({}, {}, ["metadata"]),
    "mesh": ({}, {}, ["vertices", "triangles"]),
    "vertices": ({}, {}, ["vertex"]),
    "vertex": ({"x": NUMBER, "y": NUMBER, "z": NUMBER}, {}, []),
    "triangles": ({}, {}, ["triangle"]),
    "triangle": ({"v1": INDEX, "v2": INDEX, "v3": INDEX}, {}, []),
    "build": ({}, {}, ["item"]),
    "item": ({"objectid": r"[1-9][0-9]*"}, {}, []),
}
"""The part of the XML schema in appendix B.1 of the 3MF core specification that our file uses"""


@dataclass
class Read:
    parts: dict[str, bytes]
    root: ElementTree.Element
    mesh: trimesh.Trimesh
    metadata: dict[str, str]


def read(data: bytes) -> Read:
    with zipfile.ZipFile(io.BytesIO(data)) as archive:
        assert archive.testzip() is None
        parts = {entry.filename: archive.read(entry) for entry in archive.infolist()}
        assert len(parts) == len(archive.infolist()), "no part may be there twice"
    root = ElementTree.fromstring(parts[MODEL])  # noqa: S314 - written by our own code
    found = {
        kind: [list(item.attrib.values()) for item in root.iter(f"{{{CORE}}}{kind}")]
        for kind in ("vertex", "triangle")
    }
    mesh = trimesh.Trimesh(
        np.array(found["vertex"], dtype=float),
        np.array(found["triangle"], dtype=int),
        process=False,
    )
    notes = {m.attrib["name"]: m.text or "" for m in root.findall(f"{{{CORE}}}metadata")}
    return Read(parts, root, mesh, notes)


def follows_the_specification(file: Read) -> None:
    """The rules of the core specification, as far as they can be checked without its schema."""
    types = file.parts["[Content_Types].xml"].decode()
    for name in file.parts:
        assert name == "[Content_Types].xml" or f'Extension="{name.rpartition(".")[2]}"' in types
    relations = ElementTree.fromstring(file.parts["_rels/.rels"])  # noqa: S314
    assert [(r.attrib["Target"], r.attrib["Type"]) for r in relations] == [
        (f"/{MODEL}", "http://schemas.microsoft.com/3dmanufacturing/2013/01/3dmodel")
    ]
    for content in file.parts.values():
        text = content.decode("utf-8")
        assert text.startswith('<?xml version="1.0" encoding="UTF-8"?>\n')
        assert "<!" not in text, "a document type is not allowed"

    def visit(element: ElementTree.Element) -> None:
        namespace, _, kind = element.tag[1:].partition("}")
        assert namespace == CORE
        needed, more, children = RULES[kind]
        assert set(needed) <= set(element.attrib) <= set(needed) | set(more)
        for key, value in element.attrib.items():
            assert re.fullmatch({**needed, **more}[key], value), (kind, key, value)
        order = [children.index(child.tag.partition("}")[2]) for child in element]
        assert order == sorted(order)
        for child in element:
            visit(child)

    visit(file.root)
    events = ElementTree.iterparse(io.BytesIO(file.parts[MODEL]), events=["start-ns"])  # noqa: S314
    prefixes = {prefix for _, (prefix, _) in events}
    names = [item.attrib["name"] for item in file.root.iter(f"{{{CORE}}}metadata")]
    assert len(names) == len(set(names))
    for name in names:
        assert name in WELL_KNOWN or name.partition(":")[0] in prefixes - {""}
    objects = [item.attrib["id"] for item in file.root.iter(f"{{{CORE}}}object")]
    items = [item.attrib["objectid"] for item in file.root.iter(f"{{{CORE}}}item")]
    assert objects == items == ["1"]

    corners = file.mesh.faces
    assert len(corners) >= 4
    assert corners.max() < len(file.mesh.vertices)
    assert (corners[:, [0, 1, 2]] != corners[:, [1, 2, 0]]).all()
    assert len(np.unique(file.mesh.vertices, axis=0)) == len(file.mesh.vertices)
    assert file.mesh.is_watertight
    assert file.mesh.is_winding_consistent
    assert file.mesh.volume > 0
    assert (file.mesh.vertices >= 0).all()


def lies_as_printed(file: Read, part: BuiltPart, up: tuple[float, float, float]) -> None:
    """Right size, right volume, the right side on the bed, and not a mirror image."""
    low, high = (np.array(corner.toTuple()) for corner in outer_box(part.solid))
    height = abs((high - low) @ up)
    others = sorted((high - low)[np.abs(up) < 0.5])
    assert file.mesh.extents[2] == pytest.approx(height, abs=0.05)
    assert sorted(file.mesh.extents[:2]) == pytest.approx(others, abs=0.05)
    assert file.mesh.bounds[0] == pytest.approx([0, 0, 0], abs=1e-9)
    # A mirrored part would have a negative volume, because its triangles would look inward.
    assert file.mesh.volume == pytest.approx(part.solid.Volume(), rel=1e-3)
    middle = np.array(part.solid.Center().toTuple()) @ up
    lowest = min(np.array(low) @ up, np.array(high) @ up)
    assert file.mesh.center_mass[2] == pytest.approx(middle - lowest, abs=0.05)


def print_check(part: BuiltPart, chosen: str, supports: bool = False) -> PrintResult:
    return PrintResult(
        recipe_hash=part.recipe_hash,
        status="ok",
        headline="Prints without supports",
        chosen=chosen,
        directions=[
            PrintDirection(
                id=name,
                up=up,
                label=label,
                overhang_mm2=0,
                bed_contact_mm2=1,
                height_mm=1,
                fits_printer=True,
                needs_supports=supports,
            )
            for name, up, label in DIRECTIONS
        ],
    )


@pytest.mark.parametrize("name", EXAMPLE_NAMES)
def test_every_printed_example_in_every_direction(name: str) -> None:
    part = build_part(example(name))
    if name == "flange":
        assert part.recipe.requirements.material == "AL6061"
        with pytest.raises(ExportError, match="made of metal"):
            export_part(part, "3mf", run_checks(part, CheckSettings(), lambda *_: None).printing)
        return
    for chosen, up, label in DIRECTIONS:
        file = read(export_part(part, "3mf", print_check(part, chosen)))
        follows_the_specification(file)
        lies_as_printed(file, part, up)
        assert file.metadata["Title"] == part.recipe.name
        assert label in file.metadata["Description"]
        assert file.metadata["partwhisper:PrintDirection"] == label


def test_the_direction_that_the_real_check_chose() -> None:
    part = build_part(example("wall_bracket"))
    printing = run_checks(part, CheckSettings(), lambda *_: None).printing
    assert printing.chosen == "x+"
    file = read(export_part(part, "3mf", printing))
    lies_as_printed(file, part, (1, 0, 0))
    follows_the_specification(file)


@pytest.mark.parametrize(("chosen", "up"), [direction[:2] for direction in DIRECTIONS])
def test_the_part_is_turned_and_never_mirrored(chosen: str, up: tuple[float, float, float]) -> None:
    """Three pegs of different length on three sides show every wrong turn and mirror image."""
    part = built(
        {"id": "body", "type": "block", "size": [40, 40, 40]},
        {"id": "x", "type": "boss", "on": "body.right", "diameter": 8, "height": 5},
        {"id": "y", "type": "boss", "on": "body.back", "diameter": 8, "height": 10},
        {"id": "z", "type": "boss", "on": "body.top", "diameter": 8, "height": 15},
    )
    file = read(export_part(part, "3mf", print_check(part, chosen)))
    lies_as_printed(file, part, up)
    # Where each peg ends, seen from the middle of the 40 mm block, in the file.
    low, high = file.mesh.bounds
    turned = np.zeros((3, 3))
    for axis in range(3):
        length = round(high[axis] - low[axis] - 40)
        for end, sign in ((low[axis], -1), (high[axis], 1)):
            there = file.mesh.vertices[np.isclose(file.mesh.vertices[:, axis], end, atol=1e-3)]
            if sorted(np.ptp(there, axis=0))[1] < 10:  # the round end of a peg, not the block
                turned[axis, {5: 0, 10: 1, 15: 2}[length]] = sign
    assert turned[2] == pytest.approx(up)
    assert np.linalg.det(turned) == pytest.approx(1), "turned, not mirrored"


def test_only_the_infill_is_set_and_it_is_that_of_the_strength_check() -> None:
    """The file must not say more about the print than the checks count on."""
    assert any(f"({INFILL}% infill)" in line for line in not_checked("PLA"))
    part = built(BLOCK)
    file = read(export_part(part, "3mf", print_check(part, "z+")))

    settings = ElementTree.fromstring(file.parts[PRUSA])  # noqa: S314 - written by our own code
    on_object = {m.attrib["key"]: m.attrib["value"] for m in settings.iterfind("object/metadata")}
    assert on_object == {"name": "Test part", "fill_density": "100%", "fill_pattern": "rectilinear"}
    volume = settings.find("object/volume")
    assert volume is not None
    assert volume.attrib == {"firstid": "0", "lastid": str(len(file.mesh.faces) - 1)}
    on_volume = {m.attrib["key"]: m.attrib["value"] for m in volume}
    assert on_volume == {"name": "Test part", "volume_type": "ModelPart"}

    for_cura = file.root.findall(f".//{{{CORE}}}object/{{{CORE}}}metadatagroup/{{{CORE}}}metadata")
    assert [(m.attrib["name"], m.text) for m in for_cura] == [("cura:infill_sparse_density", "100")]
    assert f'xmlns:cura="{CURA}"'.encode() in file.parts[MODEL]
    # With this file Bambu Studio would take ours for one of its own projects and save over it.
    assert set(file.parts) == {"[Content_Types].xml", "_rels/.rels", MODEL, PRUSA}


@pytest.mark.parametrize("supports", [True, False])
def test_the_settings_can_be_read_by_people(supports: bool) -> None:
    part = built(BLOCK, requirements={"material": "PETG"})
    file = read(export_part(part, "3mf", print_check(part, "y-", supports)))
    needed = "needed" if supports else "not needed"
    assert file.metadata == {
        "Title": "Test part",
        "Application": "PartWhisper",
        "Description": "The part lies here as it should be printed: lying on its back. "
        f"Print it with PETG and 100% infill. Supports are {needed}.",
        "partwhisper:Material": "PETG",
        "partwhisper:Infill": "100%",
        "partwhisper:PrintDirection": "lying on its back",
        "partwhisper:Supports": needed,
    }


@pytest.mark.parametrize(
    "text",
    [
        *HOSTILE,
        '"/><metadata type="object" key="start_gcode" value="M104 S999',
        "</metadata><metadata name='x'>&lt;&amp;",
        "]]><!DOCTYPE a [<!ENTITY b SYSTEM 'file:///c:/x'>]>&b;",
        "Größe 5 µm \U0001f527",
        "\ufffe\uffff",
    ],
)
def test_names_are_only_text(text: str) -> None:
    name = f"x {text}"[:80]
    data = recipe(BLOCK) | {"name": name, "summary": name}
    part = build_part(Recipe.model_validate(data))
    file = read(export_part(part, "3mf", print_check(part, "z+")))
    follows_the_specification(file)
    shown = file.metadata["Title"]
    assert shown == one_line(name)
    assert len(file.metadata) == 7
    objects = file.root.findall(f".//{{{CORE}}}object")
    assert [item.attrib["name"] for item in objects] == [shown]
    settings = ElementTree.fromstring(file.parts[PRUSA])  # noqa: S314 - written by our own code
    values = [(item.attrib["key"], item.attrib["value"]) for item in settings.iter("metadata")]
    assert values == [
        ("name", shown),
        ("fill_density", "100%"),
        ("fill_pattern", "rectilinear"),
        ("name", shown),
        ("volume_type", "ModelPart"),
    ]


def test_the_same_part_gives_the_same_bytes() -> None:
    files = [
        export_part(part, "3mf", print_check(part, "x-"))
        for part in (build_part(example("hook")), build_part(example("hook")))
    ]
    assert files[0] == files[1]
    with zipfile.ZipFile(io.BytesIO(files[0])) as archive:
        assert {entry.date_time for entry in archive.infolist()} == {(1980, 1, 1, 0, 0, 0)}


def test_the_direction_is_never_guessed() -> None:
    part = built(BLOCK)
    good = print_check(part, "z+")
    failed = PrintResult(recipe_hash=part.recipe_hash, status="could_not_check", headline="x")
    for printing, words in [
        (None, "not finished yet"),
        (good.model_copy(update={"recipe_hash": "another part"}), "not finished yet"),
        (failed, "Use STL"),
        (good.model_copy(update={"directions": []}), "Use STL"),
    ]:
        with pytest.raises(ExportError, match=words) as error:
            export_part(part, "3mf", printing)
        assert error.value.problem.code == "no_print_direction"
        assert error.value.problem.message.endswith(".")
