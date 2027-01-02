"""The PDF drawing: read back with a small reader, and compared with the solid it came from."""

import json
import math
import os
import random
import re
import time
import zlib
from dataclasses import dataclass, field, replace
from datetime import date
from functools import cache
from itertools import combinations
from pathlib import Path
from typing import Any

import cadquery as cq
import numpy as np
import pytest
from fontTools.ttLib import TTFont

import part_whisper
from part_whisper.contracts import Measurements
from part_whisper.export import ExportError, export_part
from part_whisper.export.drawing import drawing_sheet, sheet, views
from part_whisper.export.drawing.direction import as_drawn, from_the_right
from part_whisper.export.drawing.pdf import plain, shortened, text_width, wrapped
from part_whisper.export.drawing.place import ONLY_IN_TABLE, Places
from part_whisper.export.drawing.sheet import STRENGTH, Sheet, scale_text
from part_whisper.geometry import BuildError, build_part, describe
from part_whisper.geometry.areas import SeparatedPart, separate_faces
from part_whisper.geometry.build import TrackedPart
from part_whisper.i18n import gaps
from part_whisper.i18n.catalog import TRANSLATED
from part_whisper.recipe.schema import Recipe
from tests.export.test_export import HOSTILE
from tests.geometry.parts import EXAMPLE_NAMES, example, recipe, slider

DAY = date(2027, 1, 1)
FEATURES = sorted((Path(__file__).parents[2] / "docs/features").glob("*.json"))
VIEWS = ("Front", "Right", "Top")
WORDS = {"Front": "Front view", "Right": "Right side view", "Top": "Top view"}
SETTINGS = int(os.environ.get("DRAWING_SETTINGS", "5"))
"""Random settings per example, for 12 examples. DRAWING_SETTINGS=17 tries more than 200 in all."""
FONT = Path(views.__file__).parent / "fonts" / "NotoSansHebrew-Letters.ttf"


# --------------------------------------------------------------------------- reading back


@dataclass
class Text:
    text: str
    x: float
    y: float
    size: float
    section: str


@dataclass
class Read:
    """One page of a PDF file, in millimeters."""

    width: float
    height: float
    title: str
    texts: list[Text] = field(default_factory=list)
    lines: dict[str, list[Any]] = field(default_factory=dict)
    """Points along every line, for every named section of the page"""
    letters: dict[int, str] = field(default_factory=dict)
    """What the numbers in the font for Hebrew mean"""

    def words(self) -> str:
        return " | ".join(text.text for text in self.texts)

    def within(self, section: str) -> set[str]:
        return {text.text for text in self.texts if text.section == section}

    def box(self, section: str) -> tuple[float, float, float, float]:
        points = np.vstack(self.lines[section])
        (left, bottom), (right, top) = points.min(axis=0), points.max(axis=0)
        return left, bottom, right, top


TOKEN = re.compile(rb"\((?:\\.|[^\\()])*\)|<[0-9A-F]+>|/\w+|[\[\]]|[-+]?[0-9.]+|[A-Za-z]+")


SPACING = 0.5
"""Distance in mm between the points on a line, much smaller than a number on the sheet"""


def read_pdf(data: bytes) -> Read:
    """Reads what our own writer makes, and fails for anything else."""
    assert data.startswith(b"%PDF-1.7\n")
    assert data.endswith(b"%%EOF\n")
    table = int(re.findall(rb"startxref\n(\d+)\n", data)[-1])
    assert data[table:].startswith(b"xref\n")
    places = [int(place) for place in re.findall(rb"(\d{10}) 00000 n ", data[table:])]
    for number, place in enumerate(places, 1):
        assert data[place:].startswith(f"{number} 0 obj\n".encode())
    assert len(re.findall(rb"/Type /Page\b", data)) == 1
    assert b"/Count 1 " in data
    page = re.search(rb"/MediaBox \[0 0 ([\d.]+) ([\d.]+)\]", data)
    stream = re.search(rb"/Length (\d+) /Filter /FlateDecode >>\nstream\n", data)
    title = re.search(rb"/Title <FEFF([0-9A-F]*)>", data)
    assert page is not None
    assert stream is not None
    assert title is not None
    content = data[stream.end() : stream.end() + int(stream[1])]
    assert data[stream.end() + int(stream[1]) :].startswith(b"\nendstream\nendobj\n")
    read = Read(
        float(page[1]) / 72 * 25.4,
        float(page[2]) / 72 * 25.4,
        bytes.fromhex(title[1].decode()).decode("utf-16-be"),
    )
    if b"/H 8 0 R" in data:
        read.letters = _read_font(data)
    _read_page(zlib.decompress(content), read)
    return read


def _read_font(data: bytes) -> dict[int, str]:
    """The font in the file is ours, and the file says the right width and letter for each shape."""
    small = re.search(rb"/Length (\d+) /Length1 (\d+) /Filter /FlateDecode >>\nstream\n", data)
    widths = re.search(rb"/W \[1 \[([\d ]+)\]\]", data)
    assert small is not None
    assert widths is not None
    font = zlib.decompress(data[small.end() : small.end() + int(small[1])])
    assert font == FONT.read_bytes()
    assert len(font) == int(small[2])
    with TTFont(FONT) as shapes:
        order = shapes.getGlyphOrder()
        assert [int(wide) for wide in widths[1].split()] == [
            shapes["hmtx"][name][0] for name in order[1:]
        ]
        codes = shapes.getBestCmap() or {}
        letters = {shapes.getGlyphID(name): chr(code) for code, name in codes.items()}
    meaning = re.findall(rb"<([0-9A-F]{4})> <([0-9A-F]{4})>\n", data)
    assert {int(number, 16): chr(int(code, 16)) for number, code in meaning} == letters
    assert len(letters) == len(order) - 1
    return letters


def _read_page(content: bytes, read: Read) -> None:
    stack: list[Any] = []
    section, size, place, font, written = "", 0.0, (0.0, 0.0), b"", ""
    path: list[Any] = []
    assert TOKEN.sub(b"", content).strip() == b""
    for token in TOKEN.findall(content):
        if token[:1] in b"(</[]" or re.fullmatch(rb"[-+]?[0-9.]+", token):
            stack.append(token)
            continue
        numbers = [float(value) for value in stack if value[:1] not in b"(</[]"]
        match token.decode():
            case "cm":
                assert numbers == pytest.approx([72 / 25.4, 0, 0, 72 / 25.4, 0, 0], abs=1e-5)
            case "BMC":
                assert section == ""
                section = stack[0][1:].decode()
            case "EMC":
                section = ""
            case "m":
                path = [np.array([numbers])]
            case "l":
                a, b = path[-1][-1], np.array(numbers)
                path.append(np.linspace(a, b, int(math.dist(a, b) / SPACING) + 2))
            case "c":
                a, (b, c, d) = path[-1][-1], np.array(numbers).reshape(3, 2)
                steps = int((math.dist(a, b) + math.dist(b, c) + math.dist(c, d)) / SPACING)
                t = np.linspace(0, 1, steps + 12)[:, None]
                path.append(
                    (1 - t) ** 3 * a + 3 * (1 - t) ** 2 * t * b + 3 * (1 - t) * t**2 * c + t**3 * d
                )
            case "S" if path:
                read.lines.setdefault(section, []).append(np.vstack(path))
                path = []
            case "f":
                path = []
            case "Tf":
                size, font = numbers[0], stack[0]
            case "Tm":
                place = numbers[4], numbers[5]
            case "Tj" if font == b"/H":
                codes = bytes.fromhex(stack[0][1:-1].decode()).decode("utf-16-be")
                written += "".join(read.letters[ord(code)] for code in codes)
            case "Tj":
                text = re.sub(rb"\\(\d{3})", lambda code: bytes([int(code[1], 8)]), stack[0][1:-1])
                written += text.decode("cp1252")
            case "ET":
                read.texts.append(Text(written, *place, size, section))
                written = ""
            case "J" | "j" | "w" | "d" | "G" | "g" | "re" | "S" | "BT" | "Tr" | "q" | "Q":
                pass
            case other:
                raise AssertionError(f"unknown command {other}")
        stack = []
    assert section == ""


# --------------------------------------------------------------------------- checks


def check(part: Any) -> tuple[Sheet, Read]:
    """Everything that has to be true for the drawing of any part."""
    sheet, data = drawing_sheet(part, DAY)
    read = read_pdf(data)
    assert (read.width, read.height) == pytest.approx((sheet.width, sheet.height), abs=0.01)
    assert {round(read.width), round(read.height)} == {210, 297}

    # The layout knows a box for every text that is in the file, and none of them overlap.
    assert sorted(text for text, _ in sheet.labels) == sorted(text.text for text in read.texts)
    for text, (left, bottom, right, top) in sheet.labels:
        assert min(left, bottom) >= 10, text
        assert right <= sheet.width - 10, text
        assert top <= sheet.height - 10, text
    for (one, a), (other, b) in combinations(sheet.labels, 2):
        apart = a[2] <= b[0] or b[2] <= a[0] or a[3] <= b[1] or b[3] <= a[1]
        assert apart, f"{one} and {other} overlap"

    measured = describe(part).measurements
    assert measured is not None
    wide, deep, tall = measured.size
    wanted = {"Front": (wide, tall), "Right": (deep, tall), "Top": (wide, deep)}
    boxes = {name: read.box(f"{name}Visible") for name in VIEWS}
    for name in VIEWS:
        left, bottom, right, top = boxes[name]
        size = right - left, top - bottom
        close = 0.02 + 1e-3 * sheet.scale * max(wanted[name])
        assert size == pytest.approx([sheet.scale * value for value in wanted[name]], abs=close)
        for line in (*read.lines[f"{name}Visible"], *read.lines.get(f"{name}Sizes", [])):
            assert line.min() >= 10
            assert line[:, 0].max() <= sheet.width - 10
            assert line[:, 1].max() <= sheet.height - 10
    # Third angle: the top view is above the front view, and the right view is on its right.
    assert boxes["Top"][0] == pytest.approx(boxes["Front"][0], abs=0.05)
    assert boxes["Right"][1] == pytest.approx(boxes["Front"][1], abs=0.05)
    assert boxes["Top"][1] > boxes["Front"][3]
    assert boxes["Right"][0] > boxes["Front"][2]

    _numbers_are_free(sheet, read)
    _sliders_are_shown(part, sheet, read, measured)
    return sheet, read


def _numbers_are_free(sheet: Sheet, read: Read) -> None:
    """No number in a view stands on a line of the part."""
    for placed in sheet.views:
        name = placed.board.view.way.name.capitalize()
        lines = [*read.lines[f"{name}Visible"], *read.lines.get(f"{name}Hidden", [])]
        points = np.vstack(lines) - (placed.x, placed.y)
        for mark in placed.board.marks:
            left, bottom, right, top = mark.box
            x, y = points.T
            assert not ((x > left) & (x < right) & (y > bottom) & (y < top)).any(), mark.text


def expected_text(unit: str, value: float) -> str:
    return {"mm": f"{round(value, 2):g} mm", "deg": f"{round(value, 1):g}°"}.get(unit, f"{value:g}")


def _beside(read: Read, one: Text) -> list[str]:
    """The texts to the right of a text, on the same line of the table."""
    found = [text for text in read.texts if text.section == "Texts" and text.y == one.y]
    return [text.text for text in sorted(found, key=lambda text: text.x) if text.x > one.x]


def _begins(label: str, line: str) -> bool:
    """Is this line the beginning of the label? Hebrew stands in the file as it is drawn."""
    right = from_the_right(label)
    return any(
        line in (as_drawn(label[:end], right), as_drawn(f"{label[:end].rstrip()}...", right))
        for end in range(len(label), 0, -1)
    )


def _sliders_are_shown(part: Any, sheet: Sheet, read: Read, measured: Measurements) -> None:
    """Every slider has a row with its measured value, or a mark that says it was not measured."""
    assert len(sheet.rows) >= len(part.recipe.parameters)
    texts = iter(read.texts)
    for slider_, row in zip(part.recipe.parameters, sheet.rows, strict=False):
        assert row.slider == slider_.id
        beside = next(
            found
            for text in texts  # goes on where the last row was found
            if text.size < 5 and _begins(row.label, text.text)
            if len(found := _beside(read, text)) >= 2
        )
        value = measured.parameters.get(slider_.id)
        if value is None:
            assert row.value.endswith(" *") or row.value.startswith("Not found"), row
            assert sheet.drawn_in(row) is None
        elif part.recipe.display_unit == "mm" and "set to" not in row.value:
            assert beside[0] == expected_text(slider_.unit, value)
        if "set to" not in row.value:
            assert beside[0] == row.value
        # What the table says about the views is true.
        assert beside[1] == (sheet.drawn_in(row) or "Only here")
        if row.wish is not None and beside[1] != "Only here":
            view = next(name for name in VIEWS if WORDS[name] == beside[1])
            assert row.wish.text in read.within(f"{view}Sizes")
            assert row.value.split(" ")[0].rstrip("°") in row.wish.text


def block(x: float, y: float, z: float, **more: Any) -> dict[str, Any]:
    sliders = [
        slider(name, value, {"kind": "size", "axis": axis}, label=label)
        for name, value, axis, label in (
            ("w", x, "x", "Width"),
            ("d", y, "y", "Depth"),
            ("h", z, "z", "Height"),
        )
    ]
    return recipe({"id": "body", "type": "block", "size": ["w", "d", "h"]}, sliders=sliders, **more)


def checked(data: dict[str, Any]) -> tuple[Sheet, Read]:
    return check(build_part(Recipe.model_validate(data)))


@cache
def built(name: str) -> TrackedPart:
    """The finished example. Tests share it, so they must not change it."""
    part = build_part(example(name))
    assert isinstance(part, TrackedPart)
    return part


@cache
def drawn(name: str) -> tuple[Sheet, Read]:
    """The checked drawing of an example, also shared"""
    return check(built(name))


@pytest.fixture(scope="module", params=EXAMPLE_NAMES)
def name(request: pytest.FixtureRequest) -> str:
    """Every example. Its tests run one after the other, so that they can share the part."""
    return request.param


# --------------------------------------------------------------------------- the examples


def test_every_example(name: str) -> None:
    part = built(name)
    sheet, read = drawn(name)
    assert all(isinstance(text, str) for text, _ in sheet.labels)
    # Every size that was measured can also be drawn.
    only_in_table = [row for row in sheet.rows if sheet.drawn_in(row) is None]
    assert all(row.value.endswith(" *") for row in only_in_table), only_in_table
    assert ONLY_IN_TABLE not in sheet.notes
    words = read.words()
    assert part.recipe.name in words
    assert read.title == part.recipe.name
    assert "3D view" in words


@pytest.mark.parametrize("path", FEATURES, ids=lambda path: path.stem)
def test_every_kind_of_feature(path: Path) -> None:
    checked(json.loads(path.read_text(encoding="utf-8")))


@pytest.mark.slow
def test_random_slider_settings(name: str) -> None:
    chance = random.Random(f"drawing {name}")  # noqa: S311 - always the same settings
    drawn = 0
    for _ in range(SETTINGS):
        values = {}
        for one in example(name).parameters:
            steps = round((one.max - one.min) / one.step)
            value = one.min + chance.randint(0, steps) * one.step
            values[one.id] = round(min(value, one.max), 6)
        try:
            part = build_part(example(name, **values))
        except BuildError:
            continue  # its message is tested in test_sliders.py
        check(part)
        drawn += 1
    assert drawn >= SETTINGS * 0.8


@pytest.mark.speed
def test_an_example_takes_less_than_5_seconds(name: str) -> None:
    part = built(name)
    start = time.perf_counter()
    export_part(part, "pdf")
    assert time.perf_counter() - start < 5


def plate_with_holes(sliders: int) -> dict[str, Any]:
    """100 holes, and a slider for the place of each of the first ones"""
    at: list[list[Any]] = [[20 * (n % 10) - 90, 20 * (n // 10) - 90] for n in range(100)]
    places = []
    for n in range(sliders):
        measure = {"kind": "to_face", "feature": "h", "position": n + 1, "face": "body.left"}
        places.append(slider(f"p{n}", at[n][0] + 100, measure, label=f"Hole {n + 1}"))
        at[n][0] = f"p{n} - 100"
    plate = {"id": "body", "type": "block", "size": [200, 200, 5]}
    hole = {"id": "h", "type": "hole", "on": "body.top", "at": at, "diameter": 8}
    return recipe(plate, hole, sliders=places)


@pytest.mark.speed
def test_very_many_sizes_take_less_than_15_seconds() -> None:
    part = build_part(Recipe.model_validate(plate_with_holes(60)))
    start = time.perf_counter()
    export_part(part, "pdf")
    assert time.perf_counter() - start < 15


# --------------------------------------------------------------------------- what it says


@pytest.mark.parametrize("name", ["wall_bracket"], indirect=True)
def test_title_block_and_notes(name: str) -> None:
    sheet, read = drawn(name)
    words = read.words()
    for text in (
        "60 x 50 x 60 mm",
        "PLA",
        "43 g, solid inside",
        f"{scale_text(sheet.scale)} (print at 100%)",
        "millimeter (mm)",
        "2027-01-01",
        "Third angle projection",
        f"Made with PartWhisper {part_whisper.__version__}",
        STRENGTH,
        "Screw holes: 2 x 4.5 mm, for M4 screws.",
        "All sizes were measured on the finished part.",
    ):
        assert text in words
    assert "2 x Ø4.5" in read.within("FrontSizes")
    assert "60" in read.within("TopSizes") | read.within("FrontSizes")


@pytest.mark.parametrize("name", ["wall_bracket"], indirect=True)
def test_hidden_edges_and_centre_lines(name: str) -> None:
    """The bracket has two screw holes, seen from the front and hidden from the other sides."""
    _, read = drawn(name)
    assert "FrontHidden" not in read.lines
    assert len(read.lines["RightHidden"]) == 2
    assert len(read.lines["TopHidden"]) == 4
    assert len(read.lines["FrontCentres"]) == 4
    assert len(read.lines["RightCentres"]) == 1
    assert len(read.lines["TopCentres"]) == 2


@pytest.mark.parametrize("name", ["flange"], indirect=True)
def test_metal_has_no_word_about_the_inside_of_a_print(name: str) -> None:
    _, read = drawn(name)
    assert "142 g" in {text.text for text in read.texts}
    assert "4 x Ø6.6" in read.within("TopSizes")


@pytest.mark.parametrize("name", ["knob"], indirect=True)
def test_what_was_not_measured_is_marked(name: str) -> None:
    sheet, read = drawn(name)
    values = {row.slider: row.value for row in sheet.rows}
    assert values["grips"] == "10 *"
    assert values["diameter"] == "40 mm"
    assert "* Set value. It was not measured on the finished part." in read.words()


def test_sizes_come_from_the_solid_and_not_from_the_recipe() -> None:
    """The part is 60 mm wide, but the recipe says 70."""
    part = replace(built("wall_bracket"), recipe=example("wall_bracket", width=70))
    sheet, read = check(part)
    assert sheet.rows[0].value == "60 mm (set to 70 mm)"
    assert "(set to 70 mm)" in read.words()
    drawn = set().union(*(read.within(f"{name}Sizes") for name in VIEWS))
    assert "60" in drawn
    assert "70" not in drawn


def test_a_hole_that_is_missing_shows_up() -> None:
    part = build_part(example("wall_bracket"))
    plug = cq.Solid.makeCylinder(2.25, 5, cq.Vector(18, 20, 50), cq.Vector(0, 1, 0))
    part.solid = part.solid.fuse(plug).clean().Solids()[0]
    sheet, data = drawing_sheet(part, DAY)
    read = read_pdf(data)
    assert "Screw holes: 1 x 4.5 mm, for an M4 screw." in read.words()
    assert "2 x Ø4.5" not in read.within("FrontSizes")
    assert "Ø4.5" in read.within("FrontSizes")
    row = next(row for row in sheet.rows if row.slider == "hole_edge")
    assert row.value == "Not found (set to 12 mm)"
    assert sheet.drawn_in(row) is None


POCKET = {"id": "cut", "type": "pocket", "on": "body.top", "at": [[0, 0]], "size": [20, 20]}


@pytest.mark.parametrize(
    ("goal", "words"),
    [
        ({"target": 8}, "8 mm"),
        ({"at_least": 8}, "at least 8 mm"),
        ({"at_most": 8}, "at most 8 mm"),
        ({"at_least": 8, "at_most": 9}, "at least 8 mm, at most 9 mm"),
    ],
)
def test_a_size_that_was_asked_for_and_is_missing_shows_up(
    goal: dict[str, float], words: str
) -> None:
    """A pocket has cut the hole away. A workshop may see only this sheet."""
    plate = {"id": "body", "type": "block", "size": [60, 40, 10]}
    hole = {"id": "opening", "type": "hole", "on": "body.top", "diameter": 8}
    hole["at"] = [[0, 0]]
    measure = {"kind": "diameter", "feature": "opening"}
    wanted = {"dimensions": [{"label": "Opening", "measure": measure, **goal}]}
    width = slider("w", 60, {"kind": "size", "axis": "x"}, label="Width")
    data = recipe(plate, hole, {**POCKET, "depth": 11}, sliders=[width], requirements=wanted)
    sheet, read = checked(data)
    row = sheet.rows[1]
    assert (row.label, row.value) == ("Opening", f"Not found (asked for {words})")
    assert sheet.drawn_in(row) is None
    text = read.words().replace(" | ", " ")
    assert row.value in text
    explained = "“Not found” means that the finished part does not have this size."
    assert explained in text
    assert "All other sizes were measured on the finished part." in text
    for language in TRANSLATED:
        assert not gaps(row.value, language)
        assert not gaps(explained, language)
        assert not gaps(ONLY_IN_TABLE, language)


def test_a_size_that_was_asked_for_but_is_not_clear_shows_up() -> None:
    """A hole runs into the slot, so the slot has no clear length."""
    plate = {"id": "body", "type": "block", "size": [60, 40, 10]}
    slot = {"id": "s", "type": "slot", "on": "body.top", "at": [[0, 0]], "length": 20, "width": 6}
    hole = {"id": "h", "type": "hole", "on": "body.top", "at": [[9, 0]], "diameter": 9}
    measure = {"kind": "extent", "feature": "s", "direction": "length"}
    wanted = {"dimensions": [{"label": "Slot", "measure": measure, "target": 20}]}
    width = slider("w", 60, {"kind": "size", "axis": "x"}, label="Width")
    sheet, read = checked(recipe(plate, slot, hole, sliders=[width], requirements=wanted))
    assert sheet.rows[1].value == "Not measured (asked for 20 mm)"
    assert "All other sizes were measured on the finished part." in read.words()
    assert not any("Not found" in note for note in sheet.notes)
    assert not any(gaps(sheet.rows[1].value, language) for language in TRANSLATED)


def test_inches() -> None:
    _, read = checked(block(50.8, 25.4, 3.175, display_unit="in"))
    words = read.words()
    assert "2 x 1 x 0.125 in" in words
    assert "inch (in)" in words
    assert "0.125 in" in words
    drawn = set().union(*(read.within(f"{name}Sizes") for name in VIEWS))
    assert drawn == {"2", "1", "0.125"}


@pytest.mark.parametrize(
    ("size", "scale"),
    [
        ((2, 2, 2), "20:1"),
        ((2, 1, 0.2), "50:1"),
        ((1000, 600, 400), "1:10"),
        ((1000, 10, 2), "1:5"),
        ((10, 10, 1000), "1:5"),
        ((1000, 1000, 1), "1:20"),
        ((0.5, 0.5, 300), "1:2"),
        ((2000, 1800, 1500), "1:50"),
    ],
)
def test_tiny_and_huge_parts(size: tuple[float, float, float], scale: str) -> None:
    _, read = checked(block(*size))
    assert f"{scale} (print at 100%)" in read.words()
    # Paper and letters keep their size, whatever the size of the part is.
    assert min(text.size for text in read.texts) >= 2
    assert all(text.size == 3.5 for text in read.texts if text.section.endswith("Sizes"))


def test_a_plate_with_very_many_holes() -> None:
    hole = {"id": "h", "type": "hole", "on": "body.top", "at": [[-45, -20]], "diameter": "d"}
    grid = {"id": "g", "type": "linear_pattern", "of": ["h"], "axis": "x", "count": 10}
    grid |= {"spacing": 10, "second_axis": "y", "second_count": 5, "second_spacing": 10}
    plate = {"id": "body", "type": "block", "size": [100, 50, 5]}
    measure = {"kind": "diameter", "feature": "h"}
    data = recipe(plate, hole, grid, sliders=[slider("d", 4, measure)])
    _, read = checked(data)
    assert "50 x Ø4" in read.within("TopSizes")
    assert {"(100)", "(50)", "(5)"} <= {text.text for text in read.texts}


def test_a_long_search_for_places_stops_and_the_sheet_says_so(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """The limit counts tries, so the sheet is the same on a slow and on a fast computer."""
    search, used = Places.arrange, []

    def counted(self: Places, levels: int, limit: int) -> Any:
        boards, tries = search(self, levels, limit)
        used.append((tries, limit))
        return boards, tries

    monkeypatch.setattr(Places, "arrange", counted)
    monkeypatch.setattr(sheet, "TRIES", 400)
    found, read = check(built("hook"))
    assert used[0][1] == 200
    assert used[0][0] >= 200
    assert sum(tries for tries, _ in used) < 1000
    drawn = [found.drawn_in(row) is not None for row in found.rows]
    assert any(drawn)
    assert not all(drawn)
    assert len(found.rows) == len(example("hook").parameters)
    assert ONLY_IN_TABLE in read.words()
    assert drawing_sheet(built("hook"), DAY)[0].notes == found.notes


def test_sixty_sliders_with_long_names_fit_on_the_page() -> None:
    data = block(40, 30, 20)
    for number in range(57):
        label = f"Slider number {number} with quite a long name for only one single size"
        data["parameters"].append(slider(f"s{number}", 1234.56 + number, label=label))
    sheet, _ = checked(data)
    assert len(sheet.rows) == 60


# --------------------------------------------------------------------------- texts


@pytest.mark.parametrize(
    "text",
    [
        *HOSTILE,
        ") Tj ET Q (\\) <</JS (x)>> stream",
        "endstream endobj 1 0 obj",
        "\\",
        "((((",
        "\\051 Tj",
        "%PDF-1.7 /Title <FEFF>",
    ],
)
def test_texts_of_the_user_are_only_texts(text: str) -> None:
    data = block(40, 30, 20, name=f"x {text}"[:80])
    data["parameters"][0]["label"] = f"x {text}"[:80]
    _, read = checked(data)  # reads the file again, and fails for every unknown command
    assert read.title.startswith("x")
    assert read.title.isprintable()


@pytest.mark.parametrize("name", ["W" * 80, "word " * 16, "Averyverylongname" * 4, "i" * 80])
def test_very_long_names(name: str) -> None:
    data = block(40, 30, 20, name=name)
    data["parameters"][0]["label"] = name
    _, read = checked(data)
    assert read.title == name.strip()


@pytest.mark.parametrize(
    ("name", "label"), [("حامل للحائط", "عرض"), ("墙上支架", "宽度"), ("מדף رف", "רוחב عرض")]
)
def test_letters_that_the_fonts_lack_are_never_shown_wrong(name: str, label: str) -> None:
    data = block(40, 30, 20, name=name)
    data["parameters"][0]["label"] = label
    sheet, read = checked(data)
    words = read.words()
    assert "?" not in words
    assert sheet.rows[0].label == "W"  # the short name of the slider
    assert read.title == name
    assert "Name: see the notes" in words
    assert "The name of this part has letters that can't be printed here." in words
    assert "Some names of sizes have letters that can't be printed here." in words


@pytest.mark.parametrize(
    ("text", "shown", "complete"),
    [
        ("Größe, façade, Ø 5 µm – “x”", "Größe, façade, Ø 5 µm – “x”", True),
        ("Łódź śruba", "Lódz sruba", True),
        ("5 − 3 ≤ 4", "5 - 3 <= 4", True),
        ("Hook 🪝 for coats", "Hook for coats", True),
        ("Крюк", "", False),
        ("מתלה 5", "מתלה 5", True),
        ("גֹּבַהּ בְּס״מ", "גבה בס״מ", True),
        ("رف 5", "5", False),
        ("מדף رف", "מדף", False),
        ("フック", "", False),
    ],
)
def test_letters_of_the_fonts(text: str, shown: str, complete: bool) -> None:
    assert plain(text) == (shown, complete)


def hebrew(text: str) -> str:
    """Small letters stand for Hebrew ones here, so that the order can be read in any editor."""
    return "".join(chr(0x5D0 + ord(c) - ord("a")) if "a" <= c <= "z" else c for c in text)


@pytest.mark.parametrize(
    ("text", "seen"),
    [
        ("abc", "cba"),
        ('mdp 30 s"m M4', 'M4 m"s 30 pdm'),
        ("abc (def)", "(fed) cba"),
        ("abc (M4)", "(M4) cba"),
        ("abc 4.5 x 1,200", "1,200 x 4.5 cba"),
        ("abc 10-20", "10-20 cba"),
        ("abc 45° de", "ed 45° cba"),
        ("abc, M4 X 20, de", "ed ,M4 X 20 ,cba"),
        ("abc...", "...cba"),
        ("30 abc", "cba 30"),
        ("SHELF abc 30 CM", "SHELF 30 cba CM"),
        ("M4 abc def", "M4 fed cba"),
        ("SHELF (abc) 5", "SHELF (cba) 5"),
        ("SHELF 30 (M4)", "SHELF 30 (M4)"),
        ("", ""),
    ],
)
def test_hebrew_is_read_from_right_to_left(text: str, seen: str) -> None:
    """The expected orders are those of the Unicode standard. A browser shows the same."""
    assert as_drawn(hebrew(text)) == hebrew(seen)


def test_hebrew_names_on_the_sheet() -> None:
    data = block(40, 30, 20, name='מדף 30 ס"מ M4')
    data["parameters"][0]["label"] = "רוחב (מבחוץ)"
    data["parameters"][1]["label"] = "Depth עומק"
    data["parameters"][2]["label"] = "הגובה של המדף כולו מהרצפה ועד לקצה העליון שלו"
    sheet, read = checked(data)
    places = dict(sheet.labels)
    assert read.title == 'מדף 30 ס"מ M4'
    assert "can't be printed" not in read.words()
    # A Hebrew text ends at the right edge of its column, and a mixed one begins at the left.
    name = places['M4 מ"ס 30 ףדמ']
    assert name[2] == pytest.approx(places["2027-01-01"][0] + 31, abs=6)
    first, second = places["(ץוחבמ) בחור"], places["Depth קמוע"]
    assert second[0] == pytest.approx(places["Size"][0], abs=0.3)
    assert first[2] > second[2]
    lines = [box for text, box in sheet.labels if text in ("הצקל דעו הפצרהמ ולוכ ףדמה לש הבוגה",)]
    assert all(box[2] == pytest.approx(first[2], abs=0.3) for box in lines)


def test_only_a_sheet_with_hebrew_has_a_font_inside() -> None:
    with_font = export_part(build_part(Recipe.model_validate(block(9, 9, 9, name="מדף"))), "pdf")
    without = export_part(build_part(Recipe.model_validate(block(9, 9, 9, name="Shelf"))), "pdf")
    assert b"FontFile2" in with_font
    assert b"FontFile2" not in without
    assert len(with_font) - len(without) < 6000


def test_width_and_length_of_texts() -> None:
    assert text_width("10", 10) == pytest.approx(11.12)
    assert text_width("WW", 1, bold=True) > text_width("ii", 1, bold=True)
    assert shortened("A long name", 3, 10) == "A lon..."
    assert shortened("Short", 3, 50) == "Short"
    lines = wrapped("some words in a row and more of them", 3, 20, 2)
    assert len(lines) == 2
    assert lines[1].endswith("...")
    assert all(text_width(line, 3) <= 20 for line in lines)


# --------------------------------------------------------------------------- the file


def test_the_same_part_on_the_same_day_gives_the_same_file() -> None:
    """Another process gives the same file too: see test_the_real_functions of the worker."""
    part = built("wall_bracket")
    first = drawing_sheet(part, DAY)[1]
    assert drawing_sheet(part, DAY)[1] == first
    assert drawing_sheet(part, date(2027, 1, 2))[1] != first


def test_the_font_comes_with_its_license() -> None:
    license_text = (FONT.parent / "OFL.txt").read_text(encoding="utf-8")
    with TTFont(FONT) as font:
        assert license_text.startswith(f"{font['name'].getDebugName(0)}\n")
    assert "SIL OPEN FONT LICENSE Version 1.1" in license_text


def test_the_lines_that_only_the_checks_need_are_not_drawn() -> None:
    """For the stress check, a face of this part is divided by a line that is not really there."""
    part = built("phone_stand")
    divided = separate_faces(part)
    assert isinstance(divided, SeparatedPart)
    assert drawing_sheet(divided, DAY)[1] == drawing_sheet(part, DAY)[1]


def test_the_file_tells_nothing_about_the_computer() -> None:
    data = export_part(built("spacer"), "pdf")
    info = data[data.rindex(b"<< /Title") :]
    assert b"/Creator (PartWhisper)" in info
    assert not re.search(rb"Date|Author|Producer|[A-Za-z]:\\|/home/|/Users/", data)


def test_a_wrong_outline_is_never_drawn(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(views, "_fits", lambda *_: False)
    part = built("spacer")
    with pytest.raises(ExportError) as error:
        export_part(part, "pdf")
    assert error.value.problem.code == "no_drawing"
    assert error.value.problem.message.endswith(".")


def test_scales_in_words() -> None:
    assert [scale_text(scale) for scale in (20, 1, 0.5, 0.1, 0.0002)] == [
        "20:1",
        "1:1",
        "1:2",
        "1:10",
        "1:5000",
    ]
    assert math.isclose(1 / 0.0002, 5000)
