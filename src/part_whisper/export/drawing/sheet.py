"""Puts the views, the table of sizes and the title block on one sheet of paper A4.

The views are arranged in third angle projection, and the sheet says so in words: the top view is
above the front view, and the right side view is to its right.

Owner: geometry.
"""

from __future__ import annotations

import math
from collections.abc import Callable, Iterator
from dataclasses import dataclass, field
from datetime import date

import numpy as np

from part_whisper import __version__
from part_whisper.checks.materials import MATERIALS
from part_whisper.export.drawing.direction import as_drawn, from_the_right
from part_whisper.export.drawing.pdf import (
    BELOW,
    CAPITALS,
    Page,
    Point,
    plain,
    shortened,
    text_width,
    wrapped,
)
from part_whisper.export.drawing.place import (
    ARROW,
    LEVELS,
    ONLY_IN_TABLE,
    TEXT,
    TRIES,
    Board,
    Box,
    Mark,
    Places,
    centre_lines,
)
from part_whisper.export.drawing.sizes import (
    NOT_MEASURED,
    Row,
    Sizes,
    collect,
    hole_rings,
    screw_texts,
)
from part_whisper.export.drawing.views import (
    CORNER,
    FRONT,
    RIGHT,
    TOO_MANY,
    TOP,
    Stroke,
    View,
    add_centres,
    look,
    round_things,
)
from part_whisper.export.files import one_line
from part_whisper.export.threemf import ExportError
from part_whisper.geometry.measure import Meter
from part_whisper.geometry.units import size_text
from part_whisper.recipe.schema import Material

PAPER = (210.0, 297.0)
EDGE = 10.0
"""From the edge of the paper to the frame"""
SCALES = tuple(
    value * ten
    for ten in (1000, 100, 10, 1, 0.1, 0.01, 0.001)
    for value in ((1,) if ten == 1000 else (5, 2, 1))
)
"""1000:1, 500:1, 200:1, 100:1 and so on down to 1:1000, the scales of ISO 5455"""
VISIBLE, THIN = 0.35, 0.18
"""Widths of thick and thin lines in mm, one of the line groups of ISO 128"""
DASHED = (1.6, 0.8)
CENTRE = (5.0, 1.0, 0.5, 1.0)
SIDE = 80.0
"""Width of the title block and of the column above it"""
GAP = 8.0
"""Between two views"""
CAPTION = 6.5
"""Room for the name below a view"""
SMALL, NORMAL, LARGE = 2.3, 2.9, 5.0
"""Sizes of the fonts in mm"""
LINE = 1.36
"""From one line of text to the next, as a share of the size of the font"""
STRENGTH = "This sheet is not a proof of strength."
TABLES = ((NORMAL, 2), (NORMAL, 1), (2.3, 1), (1.8, 1), (1.4, 1))
"""Size of the font in the table, and how many lines a name may have. The first that fits."""
SCREWS = 6
"""So many kinds of screw holes have a line of their own"""


@dataclass(slots=True)
class Facts:
    """What the title block says."""

    name: str
    outer_size: str
    material: str
    weight: str
    unit: str
    day: str


@dataclass(slots=True)
class Placed:
    """One view on the sheet. `x` and `y` are where the origin of the part is."""

    board: Board
    x: float
    y: float
    caption: Point


@dataclass(slots=True)
class Sheet:
    """The finished layout, before it is drawn."""

    width: float
    height: float
    scale: float
    views: list[Placed]
    corner: tuple[float, float, float] | None
    """Scale and place of the small 3D view"""
    title: Box
    columns: list[Box]
    """Where the table and the notes go"""
    table: tuple[float, int]
    """One of `TABLES`"""
    rows: list[Row]
    notes: list[str]
    facts: Facts
    labels: list[tuple[str, Box]] = field(default_factory=list)
    """Every text with the space that it covers, filled while the sheet is drawn"""

    def drawn_in(self, row: Row) -> str | None:
        for placed in self.views:
            if any(mark.wish is row.wish for mark in placed.board.marks):
                return placed.board.view.way.title
        return None


def drawing(meter: Meter, weight: float | None, today: date) -> tuple[Sheet, bytes]:
    """The sheet of a finished part, and its PDF file."""
    views = look(meter, (FRONT, RIGHT, TOP, CORNER))
    *flat, corner = views
    things, rings = round_things(meter), hole_rings(meter)
    for view in flat:
        add_centres(view, things, rings)
    sizes = collect(meter)
    sheet = _layout(
        flat,
        corner,
        sizes,
        _notes(meter, sizes, left_out=False),
        _notes(meter, sizes, left_out=True),
        _facts(meter, weight, today),
    )
    page = _draw(sheet, corner)
    return sheet, page.file(one_line(meter.recipe.name) or "Part")


# --------------------------------------------------------------------------- words


def _facts(meter: Meter, weight: float | None, today: date) -> Facts:
    recipe = meter.recipe
    name, complete = plain(one_line(recipe.name))
    size = (meter.high - meter.low).toTuple()
    return Facts(
        name=name if complete and name else "",
        outer_size=size_text(size, recipe.display_unit),
        material=_material(recipe.requirements.material),
        weight=_weight(weight, recipe.requirements.material),
        unit="inch (in)" if recipe.display_unit == "in" else "millimeter (mm)",
        day=today.isoformat(),
    )


def _material(name: Material) -> str:
    label = MATERIALS[name].label
    return label[:1].upper() + label[1:]


def _weight(grams: float | None, material: Material) -> str:
    if grams is None:
        return "not known"
    if grams >= 1000:
        text = f"{grams / 1000:.2f} kg"
    elif grams >= 10:
        text = f"{grams:.0f} g"
    else:
        text = f"{grams:.1f} g" if grams >= 0.1 else "less than 0.1 g"
    return f"{text}, solid inside" if MATERIALS[material].printed else text


def _notes(meter: Meter, sizes: Sizes, left_out: bool) -> list[str]:
    """`left_out`: not every size has found a place in the views."""
    notes = [f"Screw holes: {text}." for text in screw_texts(meter)]
    if len(notes) > SCREWS:
        more = len(notes) - SCREWS + 1
        notes[SCREWS - 1 :] = [f"There are {more} more kinds of screw holes."]
    if sizes.not_measured:
        notes.append(f"{NOT_MEASURED} Set value. It was not measured on the finished part.")
    if sizes.not_found:
        notes.append("“Not found” means that the finished part does not have this size.")
    if sizes.not_measured or sizes.not_found or sizes.unclear:
        notes.append("All other sizes were measured on the finished part.")
    else:
        notes.append("All sizes were measured on the finished part.")
    if any(wish.outer for wish in sizes.wishes):
        notes.append("A size in brackets is an outer size, for information.")
    if left_out:
        notes.append(ONLY_IN_TABLE)
    notes.append("No tolerances are given. For sizes that are not shown, use the STEP file.")
    if not plain(one_line(meter.recipe.name))[1]:
        notes.append(
            "The name of this part has letters that can't be printed here. "
            "The title of the PDF file shows it."
        )
    if sizes.short_names:
        notes.append(
            "Some names of sizes have letters that can't be printed here. "
            "Their short names stand in the table."
        )
    return notes


def scale_text(scale: float) -> str:
    return f"{scale:g}:1" if scale >= 1 else f"1:{1 / scale:g}"


# --------------------------------------------------------------------------- layout


@dataclass(slots=True)
class _Form:
    """One way to divide the paper."""

    width: float
    height: float
    views: Box
    title: Box
    columns: list[Box]
    table: tuple[float, int]
    """One of `TABLES`"""


def _layout(
    views: list[View],
    corner: View,
    sizes: Sizes,
    notes: list[str],
    notes_left_out: list[str],
    facts: Facts,
) -> Sheet:
    """`notes_left_out` are the notes when not every size has found a place in the views."""
    all_forms = _largest_forms(sizes.rows, notes, facts)
    left_out_forms = _largest_forms(sizes.rows, notes_left_out, facts)
    if not all_forms:
        raise ExportError(TOO_MANY, "no_drawing")
    tries = TRIES
    best: tuple[float, Sheet] | None = None
    largest = 0.0
    for scale in SCALES:
        bare = [_size(view.box, scale) for view in views]
        need = bare[0][0] + bare[1][0] + 30, bare[0][1] + bare[2][1] + 35
        if all(_short(form, need) > 0 for form in all_forms) and scale > SCALES[-1]:
            continue
        largest = largest or scale
        price = 0.35 * math.log2(largest / scale)
        if best is not None and 1 - price <= best[0]:
            break
        places = Places(views, sizes.wishes, scale)
        for levels in (LEVELS, 3, 2, 1, 0):
            boards = places.empty
            if levels:  # half of what is left, so that the next ones get something too
                boards, used = places.arrange(levels, tries // 2)
                tries -= used
            need = _needed(boards)
            count = sum(len(board.marks) for board in boards)
            drawn = {id(mark.wish) for board in boards for mark in board.marks}
            left_out = any(row.wish and id(row.wish) not in drawn for row in sizes.rows)
            forms = left_out_forms if left_out else all_forms
            fitting = [form for form in forms if _short(form, need) <= 0]
            if not fitting and not (forms and levels == 0 and scale == SCALES[-1]):
                continue
            form = fitting[0] if fitting else min(forms, key=lambda form: _short(form, need))
            score = count / max(1, len(sizes.wishes)) - price
            if best is None or score > best[0] + 1e-9:
                words = notes_left_out if left_out else notes
                best = score, _filled(form, boards, scale, corner, sizes.rows, words, facts)
            if count == len(sizes.wishes):
                break
    if best is None:  # no room for the table and for the note about the views
        raise ExportError(TOO_MANY, "no_drawing")
    return best[1]


def _size(box: Box, scale: float) -> tuple[float, float]:
    return (box[2] - box[0]) * scale, (box[3] - box[1]) * scale


def _short(form: _Form, need: tuple[float, float]) -> float:
    """How many millimeters are missing. Zero or less when everything fits."""
    left, bottom, right, top = form.views
    return max(need[0] - (right - left), need[1] - (top - bottom))


def _spans(boards: list[Board]) -> tuple[Box, Box, Box]:
    front, right, top = (board.extent for board in boards)
    return front, right, top


def _needed(boards: list[Board]) -> tuple[float, float]:
    front, right, top = _spans(boards)
    wide = max(front[2], top[2]) - min(front[0], top[0]) + GAP + right[2] - right[0]
    high = max(front[3], right[3]) - min(front[1], right[1]) + top[3] - top[1]
    return wide + 4, high + 2 * CAPTION + 4


def _largest_forms(rows: list[Row], notes: list[str], facts: Facts) -> list[_Form]:
    """All ways to divide the paper, with the largest letters that give at least one."""
    for table in TABLES:
        if forms := list(_forms(rows, notes, facts, table)):
            return forms
    return []


def _forms(
    rows: list[Row], notes: list[str], facts: Facts, table: tuple[float, int]
) -> Iterator[_Form]:
    """Paper lying or standing, with the texts in a column on the right or in a strip below."""
    tall = _title_height(facts)
    found: list[_Form] = []
    for width, height in (PAPER[::-1], PAPER):
        left, bottom, right, top = EDGE, EDGE, width - EDGE, height - EDGE
        title = (right - SIDE, bottom, right, bottom + tall)
        column = (right - SIDE, title[3], right, top)
        if _flow(rows, notes, [column], table) is not None:
            views = left, bottom, right - SIDE, top
            found.append(_Form(width, height, views, title, [column], table))
        wide = right - left - SIDE
        count = max(1, int(wide // 62))
        for strip in np.arange(tall, height - 2 * EDGE - 40, 2.0).tolist():
            boxes = [
                (left + wide / count * n, bottom, left + wide / count * (n + 1), bottom + strip)
                for n in range(count)
            ]
            if _flow(rows, notes, boxes, table) is not None:
                title = (right - SIDE, bottom, right, bottom + strip)
                views = left, bottom + strip, right, top
                found.append(_Form(width, height, views, title, boxes, table))
                break
    # Paper that lies is easier to read on a screen, so it comes first.
    yield from found


def _filled(
    form: _Form,
    boards: list[Board],
    scale: float,
    corner: View,
    rows: list[Row],
    notes: list[str],
    facts: Facts,
) -> Sheet:
    """Spread the views over the free space, and find room for the 3D view."""
    front, right, top = _spans(boards)
    area_left, area_bottom, area_right, area_top = form.views
    need = _needed(boards)
    free_x = max(0.0, area_right - area_left - need[0])
    free_y = max(0.0, area_top - area_bottom - need[1])
    x1 = area_left + 2 + free_x / 3 - min(front[0], top[0])
    edge = x1 + max(front[2], top[2])
    x2 = edge + GAP + free_x / 3 - right[0]
    y1 = area_bottom + 2 + CAPTION + free_y / 3 - min(front[1], right[1])
    row = y1 + max(front[3], right[3])
    y2 = row + CAPTION + free_y / 3 - top[1]
    places = [(x1, y1), (x2, y1), (x1, y2)]
    views = [
        Placed(
            board,
            x,
            y,
            (x + (board.box[0] + board.box[2]) / 2, y + span[1] - CAPTION + 2.0),
        )
        for board, (x, y), span in zip(boards, places, (front, right, top), strict=True)
    ]
    # The 3D view stands in the free corner: above the side view and beside the top view.
    left, bottom, right_end, upper = corner.box
    room = (edge + 5, row + 2 * CAPTION, area_right - 4, area_top - 4)
    room_x, room_y = room[2] - room[0], room[3] - room[1]
    size = min(room_x / (right_end - left), room_y / (upper - bottom), scale)
    shown = None
    if size * max(right_end - left, upper - bottom) >= 16:
        x = (room[0] + room[2]) / 2 - size * (left + right_end) / 2
        y = (room[1] + room[3]) / 2 - size * (bottom + upper) / 2
        shown = size, x, y
    return Sheet(
        width=form.width,
        height=form.height,
        scale=scale,
        views=views,
        corner=shown,
        title=form.title,
        columns=form.columns,
        table=form.table,
        rows=rows,
        notes=notes,
        facts=facts,
    )


# --------------------------------------------------------------------------- texts in columns


@dataclass(slots=True)
class _Text:
    """One line of text in a column."""

    x: float
    y: float
    text: str
    size: float
    bold: bool = False
    gray: float = 0.0
    edge: float | None = None
    """Where a text ends that is read from right to left"""


@dataclass(slots=True)
class _Flow:
    texts: list[_Text] = field(default_factory=list)
    lines: list[tuple[Point, Point]] = field(default_factory=list)


def _flow(
    rows: list[Row],
    notes: list[str],
    columns: list[Box],
    table: tuple[float, int],
    where: Callable[[Row], str] = lambda _: "Right side view",
) -> _Flow | None:
    """The table and the notes in these columns. None when they don't fit."""
    flow = _Flow()
    font, label_lines = table
    small = min(SMALL, font)
    number, pad = 0, 2.5
    left, bottom, right, y = columns[0]
    wide = right - left - 2 * pad
    values = [wrapped(row.value, font, 0.45 * wide, 3) for row in rows]
    value_wide = max(text_width(line, font) for lines in values for line in lines)
    where_wide = text_width("Right side view", small)
    label_wide = wide - value_wide - where_wide - 4

    def head() -> None:
        nonlocal y
        y -= 2.0 + font
        flow.texts.append(_Text(left + pad, y, "Size", font, bold=True))
        flow.texts.append(
            _Text(right - pad - where_wide - 2 - value_wide, y, "Value", font, bold=True)
        )
        flow.texts.append(_Text(right - pad - where_wide, y, "Shown in", small, bold=True))
        y -= 1.3
        flow.lines.append(((left + pad, y), (right - pad, y)))

    def next_column() -> bool:
        nonlocal number, left, bottom, right, y
        number += 1
        if number >= len(columns):
            return False
        left, bottom, right, y = columns[number]
        return True

    head()
    for row, value in zip(rows, values, strict=True):
        label = wrapped(row.label, font, label_wide, label_lines)
        tall = max(len(label), len(value)) * font * LINE + 0.5
        if y - tall < bottom + 1.5:
            if not next_column():
                return None
            head()
            if y - tall < bottom + 1.5:
                return None
        base = y - font * 1.05
        for step, line in enumerate(label):
            edge = left + pad + label_wide if from_the_right(row.label) else None
            flow.texts.append(_Text(left + pad, base - step * font * LINE, line, font, edge=edge))
        x = right - pad - where_wide - 2 - value_wide
        for step, line in enumerate(value):
            flow.texts.append(_Text(x, base - step * font * LINE, line, font))
        flow.texts.append(_Text(right - pad - where_wide, base, where(row), small, gray=0.25))
        y -= tall
    lines = [wrapped(note, SMALL + 0.2, wide, 4) for note in notes]
    tall = sum(len(line) * (SMALL + 0.2) * LINE + 0.8 for line in lines) + 2
    if y - tall < bottom + 1.0 and (not next_column() or y - tall < bottom + 1.0):
        return None
    y -= 2
    for note in lines:
        for line in note:
            y -= (SMALL + 0.2) * LINE
            flow.texts.append(_Text(left + pad, y + 0.8, line, SMALL + 0.2))
        y -= 0.8
    return flow


# --------------------------------------------------------------------------- title block


def _name_lines(facts: Facts) -> list[str]:
    return wrapped(facts.name or "Name: see the notes", LARGE, SIDE - 6, 2, bold=True)


def _title_height(facts: Facts) -> float:
    return len(_name_lines(facts)) * LARGE * LINE + 3.0 + 3 * 8.6 + 9.5 + 9.8


def _title_block(sheet: Sheet, pen: _Pen) -> None:
    left, bottom, right, top = sheet.title
    facts, page = sheet.facts, pen.page
    page.pen(VISIBLE)
    page.line((left, top), (right, top))
    # In a high strip below the views, the name has more room.
    spare = (top - bottom - _title_height(facts)) / 2
    y = top - 1.2 - spare
    for line in _name_lines(facts):
        y -= LARGE * LINE
        edge = right - 3 if from_the_right(facts.name) else None
        pen.text(left + 3, y + 1.0, line, LARGE, bold=True, edge=edge)
    y -= 1.8 + spare
    middle = (left + right) / 2 + 4
    cells = [
        (("Outer size", facts.outer_size), ("Material", facts.material)),
        (("Weight", facts.weight), ("Scale", f"{scale_text(sheet.scale)} (print at 100%)")),
        (("Unit", facts.unit), ("Date", facts.day)),
    ]
    page.pen(THIN)
    for row in cells:
        page.line((left, y), (right, y))
        page.line((middle, y), (middle, y - 8.6))
        for x, end, (caption, value) in ((left, middle, row[0]), (middle, right, row[1])):
            pen.text(x + 3, y - 2.9, caption, SMALL, gray=0.35)
            size = NORMAL
            while size > 2.0 and text_width(value, size) > end - x - 4:
                size -= 0.1
            pen.text(x + 3, y - 6.9, value, size)
        y -= 8.6
    page.line((left, y), (right, y))
    pen.text(left + 3, y - 3.9, "Third angle projection", NORMAL)
    words = "Top view above the front view, right side view on its right"
    pen.text(left + 3, y - 7.4, words, 2.1, gray=0.35)
    _projection_symbol(page, right - 9, y - 4.0)
    y -= 9.5
    page.pen(THIN)
    page.line((left, y), (right, y))
    pen.text(left + 3, y - 4.0, STRENGTH, NORMAL, bold=True)
    pen.text(left + 3, y - 7.9, f"Made with PartWhisper {__version__}", NORMAL)


def _projection_symbol(page: Page, x: float, y: float) -> None:
    """A cone without its tip, seen from its narrow end (left) and from its side (right)."""
    page.pen(THIN)
    page.circle((x - 3.5, y), 2.4)
    page.circle((x - 3.5, y), 1.2)
    page.line((x + 0.8, y - 1.2), (x + 0.8, y + 1.2), (x + 5.6, y + 2.4), (x + 5.6, y - 2.4))
    page.line((x + 5.6, y - 2.4), (x + 0.8, y - 1.2))
    page.pen(0.13, (1.6, 0.5, 0.3, 0.5))
    page.line((x - 6.5, y), (x + 6.4, y))
    page.line((x - 3.5, y - 3.1), (x - 3.5, y + 3.1))


# --------------------------------------------------------------------------- drawing


@dataclass(slots=True)
class _Pen:
    """Writes on the page, and remembers the space that every text covers."""

    page: Page
    labels: list[tuple[str, Box]]

    def text(
        self,
        x: float,
        y: float,
        text: str,
        size: float,
        *,
        bold: bool = False,
        gray: float = 0.0,
        middle: bool = False,
        edge: float | None = None,
    ) -> None:
        """With `edge`, the text is read from right to left and ends there instead."""
        text = as_drawn(text, edge is not None)
        wide = text_width(text, size, bold)
        start = x - wide / 2 if middle else x
        if edge is not None:
            start = edge - wide
        self.page.text(start, y, text, size, bold=bold, gray=gray)
        self.labels.append((text, (start, y - BELOW * size, start + wide, y + CAPITALS * size)))


def _draw(sheet: Sheet, corner: View) -> Page:
    page = Page(sheet.width, sheet.height)
    pen = _Pen(page, sheet.labels)
    page.pen(0.5)
    page.box(EDGE, EDGE, sheet.width - 2 * EDGE, sheet.height - 2 * EDGE)
    for placed in sheet.views:
        _draw_view(placed, pen)
    if sheet.corner is not None:
        scale, x, y = sheet.corner
        with page.named("Corner"):
            _strokes(page, corner.smooth, scale, x, y, 0.13, gray=0.45)
            _strokes(page, corner.visible, scale, x, y, 0.25)
        box = corner.box
        middle, below = x + scale * (box[0] + box[2]) / 2, y + scale * box[1] - CAPTION + 2.0
        pen.text(middle, below, corner.way.title, NORMAL, gray=0.25, middle=True)
    with page.named("Texts"):
        left, bottom, right, top = sheet.title
        page.pen(VISIBLE)
        if len(sheet.columns) == 1 and sheet.columns[0][0] == left:
            page.line((left, bottom), (left, sheet.height - EDGE))
        else:
            page.line((EDGE, top), (right, top))
            page.line((left, bottom), (left, top))
        _title_block(sheet, pen)
        flow = _flow(
            sheet.rows,
            sheet.notes,
            sheet.columns,
            sheet.table,
            lambda row: sheet.drawn_in(row) or "Only here",
        )
        page.pen(THIN)
        for start, end in flow.lines if flow else []:
            page.line(start, end)
        for text in flow.texts if flow else []:
            pen.text(
                text.x,
                text.y,
                text.text,
                text.size,
                bold=text.bold,
                gray=text.gray,
                edge=text.edge,
            )
    return page


def _strokes(
    page: Page,
    strokes: list[Stroke],
    scale: float,
    x: float,
    y: float,
    width: float,
    dash: tuple[float, ...] = (),
    gray: float = 0.0,
) -> None:
    page.pen(width, dash, gray)
    for stroke in strokes:
        points = [(x + a * scale, y + b * scale) for a, b in stroke.points.tolist()]
        if stroke.curved:
            page.curve(points)
        else:
            page.line(*points)


def _draw_view(placed: Placed, pen: _Pen) -> None:
    board, x, y, page = placed.board, placed.x, placed.y, pen.page
    view, scale = board.view, board.scale
    name = view.way.name.capitalize()
    with page.named(f"{name}Hidden"):
        _strokes(page, view.hidden, scale, x, y, THIN, DASHED)
    with page.named(f"{name}Smooth"):
        _strokes(page, view.smooth, scale, x, y, 0.13, gray=0.45)
    with page.named(f"{name}Visible"):
        _strokes(page, view.visible, scale, x, y, VISIBLE)
    with page.named(f"{name}Centres"):
        page.pen(0.13, CENTRE)
        for line in centre_lines(view, scale):
            page.line(*((x + a, y + b) for a, b in line.tolist()))
    with page.named(f"{name}Sizes"):
        for mark in board.marks:
            _draw_mark(mark, x, y, pen)
    title = shortened(view.way.title, NORMAL, 60)
    pen.text(*placed.caption, title, NORMAL, gray=0.25, middle=True)


def _draw_mark(mark: Mark, x: float, y: float, pen: _Pen) -> None:
    page = pen.page
    page.pen(THIN)
    for (a, b), (c, d) in mark.lines:
        page.line((x + a, y + b), (x + c, y + d))
    for (a, b), (c, d) in mark.arrows:
        length = math.hypot(c - a, d - b)
        u, v = (c - a) / length, (d - b) / length
        back_x, back_y = x + a + u * ARROW, y + b + v * ARROW
        wide = ARROW * 0.16
        page.filled(
            (x + a, y + b),
            (back_x - v * wide, back_y + u * wide),
            (back_x + v * wide, back_y - u * wide),
        )
    page.text(x + mark.at[0], y + mark.at[1], mark.text, TEXT, direction=mark.direction)
    left, bottom, right, top = mark.box
    pen.labels.append((mark.text, (x + left, y + bottom, x + right, y + top)))
