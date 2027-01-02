"""Usual things around the house, built from our own designs with the sizes of the user.

A small model understands "cap for a 22 mm stick" well, but often draws it badly. So the AI says
what it is and how large, and for usual things our code takes the design from the examples, that
people have looked at. Everything that is not usual is left to the AI.
"""

from __future__ import annotations

import json
import re
from collections.abc import Callable
from functools import lru_cache
from importlib import resources
from typing import Any

from part_whisper.ai.draft import as_draft
from part_whisper.ai.facts import Shape, Understanding, checked_sizes, largest_size, said_count
from part_whisper.ai.finish import CLEARANCE
from part_whisper.ai.said import (
    MM_PER,
    NUMBER,
    area,
    count_before,
    count_things,
    mentions,
    screw_sizes,
    size_list,
    triple,
)
from part_whisper.ai.things import about_thing, known_thing
from part_whisper.ai.tidy import asks_hole, asks_rounding, asks_sunk
from part_whisper.ai.wishes import (
    HOOKS,
    MIDDLE_HOLE,
    NO_RIM,
    WITH_FEET,
    WITH_HANDLE,
    has_equal_sides,
    is_square,
    more_than_a_bracket,
    words_left,
)
from part_whisper.ai.wording import honest_name
from part_whisper.recipe.schema import Recipe

# --------------------------------------------------------------------------- the kind of part

_PIPE = r"pipe|tube|hose|cable|cord|\brod\b|broom|pole|rohr|schlauch|kabel|stange|besen|צינור|כבל"
_LEANS = (
    r"(?<!head)(?<!ear)phone|tablet|ipad|e-?reader|\bbook|cookbook|handy|telefon|buch|טלפון|טאבלט"
    r"|נייד|ספר"
)
_STANDS_IN = (
    r"batter|akku|brush|bürste|\bpens?\b|pencil|marker|stift|screwdriver|schraubendreher|chisel"
    r"|\bfiles?\b|drill bit|bohrer|test tube|candle|kerze|סוללות|מברשות|עטים|עפרונות|מברגים|נר"
)
_HOLDS = r"holder|stand|rack|halter|ständer|block|מחזיק|מעמד|מתקן|סטנד"
_KINDS: list[tuple[Shape, str]] = [
    ("adapter", r"adapt[eo]r|reducer|reduzier|übergangsstück|מתאם"),
    ("knob", r"\bknobs?\b|round (?:handle|pull)|runder griff|ידית עגולה|knauf|drehknopf|כפתור"),
    ("wedge", r"\bwedge|door ?stop|keil\b|türstopper|טריז|מעצור"),
    ("divider", r"divider|partition|trennwand|trenner|fachteiler|מחיצה|מפריד"),
    ("plug", r"\bplug\b|stopper|stopfen|stöpsel|פקק"),
    ("cap", r"(?:\bcap\b|kappe|כיפה)|(?:\blid|deckel|מכסה).{0,40}(?:jar|tin\b|\bcan\b|glass|round"
            r"|bottle|glas|dose|rund|flasche|צנצנת|עגול|פחית|בקבוק)"),
    ("lid", r"(?:\blid|deckel|מכסה).{0,40}(?:box|case|kiste|schachtel|karton|kasten|קופס|ארגז)"),
    ("handle", r"(?:handle|\bgrip|griff|ידית)"),
    ("round", r"washer|\bring\b|spacer|sleeve|bushing?\b|\bshim|scheibe\b|hülse|buchse|דיסקית|טבעת"
              r"|שרוול"),
    ("foot", r"\bfoot\b|\bfeet\b|fuß\b|füße|\briser|רגלית|רגל ל"),
    ("hook", r"\bhooks?\b|headphones?|headset|kopfhörer"
             r"|hanger|haken|aufhäng|garderobe|(?<!\w)ווי?ם?(?!\w)|מתלה|קולב"),
    ("stand", rf"(?:{_LEANS}).{{0,25}}(?:{_HOLDS})|(?:{_HOLDS}).{{0,25}}(?:{_LEANS})"),
    ("rack", rf"(?:{_STANDS_IN}).{{0,40}}(?:{_HOLDS})|(?:{_HOLDS}).{{0,40}}(?:{_STANDS_IN})"),
    ("clip", rf"(?:{_PIPE}).{{0,25}}(?:{_HOLDS}|clip|clamp|schelle|תפס|חבק)"
             rf"|(?:{_HOLDS}|clip|clamp|schelle|תפס|חבק).{{0,25}}(?:{_PIPE})"),
    ("cup", r"\bcup\b|\bmug\b|\bpot\b|becher|\btasse\b|topf|כוס|עציץ|coaster|untersetzer|תחתית ל"),
    ("box", r"\btrays?\b|\bdish\b|\btub\b|tablett|schale\b|ablage|מגש|סבוניה|קערית"),
    ("bracket", r"bracket|winkel\b|konsole|זוויתן|זווית ל"),
]  # fmt: skip


def kind_of(facts: Understanding, text: str) -> Shape:
    """The kind that the words name. Small models miss it in other languages than English."""
    for words in (text, facts.task):
        # "A mug with a handle" is no handle, and "with four feet" is no foot.
        source = WITH_FEET.sub(" ", WITH_HANDLE.sub(" ", words))
        found: dict[Shape, int] = {}
        for kind, names in _KINDS:
            match = re.search(names, source, re.IGNORECASE | re.DOTALL)
            if match:
                found[kind] = match.start()
        if "knob" in found:
            found.pop("handle", None)  # "a round handle"
        if facts.shape in found:
            return facts.shape
        if found:
            return min(found, key=lambda kind: (found[kind], list(found).index(kind)))
    return facts.shape


# --------------------------------------------------------------------------- the designs


@lru_cache(maxsize=1)
def _designs() -> dict[str, dict[str, Any]]:
    root = resources.files("part_whisper")
    own = json.loads((root / "ai" / "prompt_examples.json").read_text(encoding="utf-8"))
    found = {name: item["draft"] for name, item in own.items()}
    for name in ("wall_bracket", "shelf_support"):
        data = json.loads((root / "examples" / f"{name}.json").read_text(encoding="utf-8"))
        found[name] = as_draft(Recipe.model_validate(data["recipe"]))
    return found


class _Sizes:
    """The sizes of the user, taken one after the other for the places of a design."""

    def __init__(self, facts: Understanding, text: str) -> None:
        self.left = [(s.of.casefold(), s.mm) for s in checked_sizes(facts, text) if s.unit != "deg"]
        self.of_user = bool(self.left)

    def take(self, words: str, *, first: bool = False) -> float | None:
        """The size with one of these words in its name, or the first one that is left."""
        for item in self.left:
            if re.search(words, item[0]):
                self.left.remove(item)
                return item[1]
        return self.left.pop(0)[1] if first and self.left else None


class _Design:
    def __init__(self, name: str) -> None:
        self.data: dict[str, Any] = json.loads(json.dumps(_designs()[name]))
        for parameter in self.data["parameters"]:
            parameter["asked"] = "no"

    def put(self, name: str, said: float | None, usual: float, label: str = "") -> float:
        """Set a size: the one of the user, or a usual one."""
        value = usual if said is None else said
        parameter = next(p for p in self.data["parameters"] if p["id"] == name)
        parameter |= {"value": value, "asked": "no" if said is None else "exact"}
        if label:
            parameter["label"] = label
        return value

    def add(self, name: str, label: str, value: float) -> None:
        new = {"id": name, "label": label, "value": value, "unit": "mm", "asked": "no"}
        self.data["parameters"].append(new)

    def feature(self, name: str) -> dict[str, Any]:
        return next(f for f in self.data["features"] if f["id"] == name)

    def drop(self, name: str) -> None:
        self.data["features"].remove(self.feature(name))


Maker = Callable[[_Sizes, Understanding, str], _Design | None]
_OWN_HEIGHT = r"height|high|deep|depth|tall"
_ACROSS = r"diam|wid|across|outer|thick|size"


def _round_up(value: float, step: float = 1.0) -> float:
    return float(-(-value // step) * step)


def _sides(sizes: _Sizes, text: str) -> tuple[float, float] | None:
    """Both sides of a square or rectangular thing. Only for a text about such a thing."""
    pair = area(text)
    if pair is None and has_equal_sides(text):
        side = sizes.take(_ACROSS, first=True)
        return (side, side) if side else None
    if pair:
        for side in pair:
            spot = next((item for item in sizes.left if abs(item[1] - side) < 1e-3), None)
            if spot:
                sizes.left.remove(spot)
    return pair


def _angular(text: str) -> bool:
    return is_square(text) or area(text) is not None or triple(text) is not None


def _cap(sizes: _Sizes, facts: Understanding, text: str) -> _Design | None:
    if _angular(text):
        sides = _sides(sizes, text)
        height = sizes.take(_OWN_HEIGHT)
        if sides is None or MIDDLE_HOLE.search(text):
            return None
        design = _Design("lid")
        design.put("box_length", sides[0], sides[0], "Width of what goes inside")
        design.put("box_width", sides[1], sides[1], "Depth of what goes inside")
        design.put("gap", None, 0.4, "Room around it")
        design.put("height", height, _round_up(min(max(12, max(sides) * 0.25), 30)))
        design.data["summary"] = "A cap with four sides, closed on top and open below."
        design.data["assumptions"] = ["The cap goes over the outside."]
        return design
    middle = MIDDLE_HOLE.search(text)
    hole = sizes.take(r"hole|bore|straw|cable|opening|inner") if middle else None
    height = sizes.take(_OWN_HEIGHT)
    thing = sizes.take(_ACROSS, first=True)
    if thing is None or (middle and hole is None) or (hole or 0) > 0.8 * thing:
        return None
    design = _Design("cap")
    design.put("rod", thing, thing, "Width of what goes inside")
    design.put("height", height, _round_up(min(max(12, thing * 0.25), 30)))
    if hole:
        design.add("hole_diameter", "Hole in the middle", hole)
        design.put("hole_diameter", hole, hole)
        opening = {"type": "hole", "id": "middle_hole", "on": "body.top", "at": [[0, 0]]}
        design.data["features"].append(opening | {"diameter": "hole_diameter"})
        design.data["summary"] = "A round cap with a hole in the middle, open below."
    return design


def _lid(sizes: _Sizes, facts: Understanding, text: str) -> _Design | None:
    if re.search(r"\bround\b|\brunde?[nrs]?\b|עגול", text, re.IGNORECASE):
        return None
    height = sizes.take(_OWN_HEIGHT) if len(sizes.left) > 2 else None
    one, two = sizes.take("", first=True), sizes.take("", first=True)
    if one is None or two is None:
        return None
    design = _Design("lid")
    design.put("box_length", one, one)
    design.put("box_width", two, two)
    design.put("height", height, 12)
    return design


def _angular_plug(sizes: _Sizes, text: str) -> _Design | None:
    sides = _sides(sizes, text)
    depth = sizes.take(r"depth|deep|height|length")
    if sides is None:
        return None
    design = _Design("plug")
    design.data["parameters"] = []
    for name, label, value in (
        ("opening_width", "Width of the hole", sides[0]),
        ("opening_depth", "Depth of the hole", sides[1]),
    ):
        design.add(name, label, value)
        design.data["parameters"][-1]["asked"] = "exact"
    design.add("gap", "Room in the hole", 0.4)
    design.add("rim", "Rim width", _round_up(min(max(3, min(sides) * 0.1), 8)))
    design.add("rim_height", "Rim height", 3)
    design.add("depth", "Depth in the hole", 10)
    design.put("depth", depth, 10)
    head = ["opening_width + 2 * rim", "opening_depth + 2 * rim", "rim_height"]
    stem = ["opening_width - gap", "opening_depth - gap", "depth"]
    design.data["features"] = [
        {"type": "block", "id": "head", "size": head, "at": [0, 0, "depth"]},
        {"type": "block", "id": "stem", "size": stem},
    ]
    design.data["fixed_faces"] = ["stem.front"]
    design.data["summary"] = "A plug with four sides and a wider rim on top."
    return design


def _plug(sizes: _Sizes, facts: Understanding, text: str) -> _Design | None:
    if _angular(text):
        return _angular_plug(sizes, text)
    depth = sizes.take(r"depth|deep|height|length") if len(sizes.left) > 1 else None
    opening = sizes.take(_ACROSS, first=True)
    if opening is None:
        return None
    design = _Design("plug")
    design.put("opening", opening, opening, "Hole to close")
    design.put("depth", depth, 10)
    design.put("rim", None, _round_up(min(max(3, opening * 0.1), 8)))
    return design


_INTO = re.compile(
    r"(?:end|adapter|it|side|seite|ende)\b[^.,;]{0,25}\b(?:goes?|fits?|slides?|plugs?|kommt|passt"
    r"|geht)? ?\b(?:into|inside|in den|in die|in das|in einen|in ein)\b|נכנס ל",
    re.IGNORECASE,
)


def _adapter(sizes: _Sizes, facts: Understanding, text: str) -> _Design | None:
    if len(sizes.left) != 2:
        return None
    large, small = sorted((mm for _, mm in sizes.left), reverse=True)
    sizes.left.clear()
    if large - small < 1:
        return None
    into = bool(_INTO.search(text))
    design = _Design("adapter_into" if into else "adapter_over")
    names = ("hose_one", "hose_two") if into else ("pipe_one", "pipe_two")
    for name, value in zip(names, (large, small), strict=True):
        design.put(name, value, value)
    if small < 14:
        design.put("wall", None, 1.5)
    return design


def _round(sizes: _Sizes, facts: Understanding, text: str) -> _Design | None:
    found = size_list(text)
    if not found:
        inner = sizes.take(r"inner|inside|hole|bore")
        height = sizes.take(r"height|thick|length|long|high|tall")
        outer = sizes.take(_ACROSS, first=True)
        if inner is None or outer is None or height is None or inner >= outer:
            return None
        found = (outer, inner, height)
    sizes.left.clear()
    design = _Design("ring")
    design.data["summary"] = "A round part with a hole through its centre."
    for name, value in zip(("outer", "inner", "height"), found, strict=True):
        design.put(name, value, value)
    return design


def _wedge(sizes: _Sizes, facts: Understanding, text: str) -> _Design | None:
    design = _Design("wedge")
    height = sizes.take(r"height|high|thick|tall")
    width = sizes.take(r"wid|broad")
    length = sizes.take(r"length|long|depth", first=True)
    length = design.put("length", length, 100)
    design.put("height", height, _round_up(length * 0.25))
    design.put("width", width, 35)
    return design


_HEADS: dict[str, tuple[float, float]] = {
    "M3": (7, 5), "M4": (9, 6), "M5": (10.5, 7), "M6": (12, 8), "M8": (15, 10),
}  # fmt: skip
"""Recess for the head of a screw: its width and depth"""


def _foot(sizes: _Sizes, facts: Understanding, text: str) -> _Design | None:
    design = _Design("foot")
    height = design.put("height", sizes.take(_OWN_HEIGHT + r"|lift|thick"), 20)
    width = design.put("width", sizes.take(_ACROSS, first=True), 40)
    if not facts.screws:
        design.drop("screw_hole")
        design.data["summary"] = "A solid round foot."
        return design
    screw = facts.screws[0].size
    if screw not in _HEADS or (said_count(facts.screws[0], text) or 1) != 1:
        return None
    wide, deep = _HEADS[screw]
    if width < wide + 8 or height < deep + 3:
        return None
    design.put("head_diameter", None, wide)
    design.put("head_depth", None, deep)
    design.feature("screw_hole")["for_screw"] = screw
    return design


def _knob(sizes: _Sizes, facts: Understanding, text: str) -> _Design | None:
    design = _Design("knob")
    shaft = sizes.take(r"shaft|axle|rod|welle|spindle|inner|hole|bore")
    space = largest_size(facts.max_size, text) or [32.0, 32.0, 18.0]
    height = sizes.take(_OWN_HEIGHT + r"|thick|length")
    height = design.put("height", height, min(18.0, space[2]))
    width = design.put("width", sizes.take(_ACROSS, first=True), min(32.0, *space[:2]))
    design.put("shaft_depth", None, _round_up(max(height - 5, height * 0.6), 0.5))
    hole = design.feature("shaft_hole")
    if shaft is not None:
        if facts.screws or shaft > width * 0.6:
            return None
        design.put("shaft", shaft, shaft)
        return design
    if len(facts.screws) != 1 or (said_count(facts.screws[0], text) or 1) != 1:
        return None
    screw = facts.screws[0].size
    design.add("hole_diameter", "Screw hole", round(0.85 * float(screw[1:]), 1))
    hole |= {"id": "screw_hole", "diameter": "hole_diameter", "for_screw": screw}
    design.data["fixed_faces"] = ["body.bottom"]
    design.data["summary"] = "A round knob with a hole for a screw from behind."
    design.data["assumptions"].append("The screw comes from behind and cuts its thread.")
    return design


def _handle(sizes: _Sizes, facts: Understanding, text: str) -> _Design | None:
    screws = facts.screws[0] if facts.screws else None
    if screws and (said_count(screws, text) or 2) != 2:
        return None
    design = _Design("handle")
    size = screws.size if screws else "M4"
    thread = float(size[1:])
    design.put("foot", None, max(12.0, _round_up(thread * 2.5)))
    design.put("height", None, max(14.0, _round_up(thread * 2.5)))
    design.put("hole_diameter", None, round(0.85 * thread, 1))
    distance = design.put("distance", sizes.take(r"dist|apart|spac|between|length", first=True), 96)
    design.feature("screw_holes")["for_screw"] = size
    return design if distance >= 50 else None


def _divider(sizes: _Sizes, facts: Understanding, text: str) -> _Design | None:
    design = _Design("divider")
    height = sizes.take(r"height|high|tall|depth|deep")
    length = sizes.take(r"length|long|wid", first=True)
    if length is None or height is None:
        return None
    design.put("length", length, length)
    design.put("height", height, height)
    design.put("foot", None, _round_up(min(max(30, height * 0.6), 90), 5))
    return design


def _clip(sizes: _Sizes, facts: Understanding, text: str) -> _Design | None:
    rod = sizes.take(_ACROSS, first=True)
    screws = facts.screws[0] if facts.screws else None
    if rod is None or rod > 60 or (screws and (said_count(screws, text) or 2) != 2):
        return None
    size = screws.size if screws else "M4"
    head = 2.2 * float(size[1:])
    design = _Design("clip")
    design.put("rod", rod, rod)
    ring = rod + 0.4 + 6
    distance = _round_up(ring + head + 6, 2)
    design.put("wall", None, 3)
    design.put("hole_distance", None, distance)
    design.put("plate_width", None, distance + _round_up(head + 8, 2))
    design.put("height", None, max(16, _round_up(head + 8, 2)))
    design.put("hole_diameter", None, 4.5)
    design.feature("screw_holes")["for_screw"] = size
    return design


def _stand(sizes: _Sizes, facts: Understanding, text: str) -> _Design | None:
    thick = sizes.take(r"thick")
    wide = sizes.take(r"wid|across|broad")
    sizes.take(r"height|high|tall|length|long")  # of the thing itself
    large = re.search(r"tablet|ipad|book|buch|טאבלט|ספר", text, re.IGNORECASE)
    design = _Design("stand")
    design.put("book", thick, 25 if large and "tab" not in text.casefold() else 12, "Thickness")
    thing = wide or (180 if large else 75)
    design.put("width", wide, min(thing, 200), "Width")
    height = 130 if large else 90
    design.put("height", None, height)
    lean = _round_up(height * 0.27)
    design.put("lean", None, lean)
    depth = 5 + (thick or 12) + 2 + lean + 6 + 30
    design.put("depth", None, _round_up(depth, 5))
    design.data["summary"] = "A stand that leans the thing back, with a lip in front."
    if re.search(r"phone|tablet|ipad|handy|telefon|טלפון|טאבלט|נייד", text, re.IGNORECASE):
        # A phone that stands upright is charged from below.
        design.add("plug", "Opening for the charging plug", 16)
        front = "lip + book + gap"
        design.data["features"].append(
            {
                "type": "block",
                "id": "plug_opening",
                "operation": "cut",
                "size": ["plug", front, "base + lip_height"],
                "at": [0, f"({front}) / 2", 0],
            }
        )
        design.data["summary"] = "A stand with a lip in front and an opening for a charging plug."
    return design


def _rack(sizes: _Sizes, facts: Understanding, text: str) -> _Design | None:
    thing = sizes.take(r"thick|diam|wid|across|shaft", first=True)
    long = sizes.take(r"length|long|height|high|tall")
    count = count_things(text) or 1
    if thing is None or count > 60:
        return None
    wall = bool(facts.screws) or bool(re.search(r"\bwall|\bwand|קיר", text, re.IGNORECASE))
    pitch = _round_up(thing + (10 if count <= 12 else 6))
    if wall:
        screws = facts.screws[0] if facts.screws else None
        if count > 10 or (screws and (said_count(screws, text) or 2) != 2):
            return None
        design = _Design("wall_rack")
        design.put("tool", thing, thing, "Width of each thing")
        design.put("gap", None, 1, "Room around each thing")
        pitch = max(pitch, _round_up(50 / count))
        design.put("depth", None, _round_up(thing + 22))
        design.put("screw_distance", None, _round_up(count * pitch * 0.6))
        design.feature("screw_holes")["for_screw"] = screws.size if screws else "M4"
        design.feature("body")["width"] = f"{count} * spacing"
        design.feature("tool_holes")["at"] = _rows(count, 1)
        design.data["summary"] = "A wall plate with a floor that has a hole for each thing."
    else:
        design = _Design("rack")
        rows = 1 if count <= 5 else 2 if count <= 12 else round((count * 0.6) ** 0.5)
        columns = -(-count // rows)
        design.put("marker", thing, thing, "Width of each thing")
        design.put("gap", None, 0.6, "Room around each thing")
        hole = _round_up(min(max((long or 50) * 0.6, 12), 50))
        design.put("hole_depth", None, hole)
        design.put("height", None, hole + 6)
        if long and hole < 50:
            # The depth of the holes follows the length of the things.
            design.add("thing_length", "Length of each thing", long)
            design.data["parameters"][-1]["asked"] = "exact"
            design.feature("marker_holes")["depth"] = "0.6 * thing_length"
            body_height = "0.6 * thing_length + 6"
            design.feature("body")["size"][2] = body_height
        body = design.feature("body")
        if rows == 1:
            design.put("depth", None, _round_up(max(thing + 14, hole * 0.7)))
        else:
            body["size"][1] = f"{rows} * spacing"
            design.data["parameters"] = [p for p in design.data["parameters"] if p["id"] != "depth"]
        body["size"][0] = f"{columns} * spacing"
        design.feature("marker_holes")["at"] = _rows(columns, rows)[:count]
        name = "a hole" if count == 1 else f"{count} holes"
        design.data["summary"] = f"A block with {name}, open on top."
    design.put("spacing", None, pitch, "Distance between the holes")
    return design


def _rows(columns: int, rows: int) -> list[list[float | str]]:
    def times(share: float) -> float | str:
        return f"{share:g} * spacing" if share else 0.0

    return [
        [times(i - (columns - 1) / 2), times(j - (rows - 1) / 2)]
        for j in range(rows)
        for i in range(columns)
    ]


def _open_box(wide: float, deep: float, height: float | None, usual: float) -> _Design:
    """An open box with four sides."""
    design = _Design("cup")
    design.data["summary"] = "An open tray with a flat bottom."
    design.data["parameters"] = []
    for name, label, value in (("width", "Width", wide), ("depth", "Depth", deep)):
        design.add(name, label, value)
        design.data["parameters"][-1]["asked"] = "exact"
    design.add("height", "Height", usual)
    design.put("height", height, usual)
    design.add("wall", "Wall thickness", 2.5)
    design.data["features"] = [
        {"type": "block", "id": "body", "size": ["width", "depth", "height"]},
        {"type": "hollow", "id": "inside", "wall": "wall", "open": ["body.top"]},
    ]
    design.data["assumptions"] = ["The sizes are measured outside."]
    return design


def _cup(sizes: _Sizes, facts: Understanding, text: str) -> _Design | None:
    flat = re.search(r"coaster|untersetzer|תחתית", f"{text} {facts.task}", re.IGNORECASE)
    if _angular(text):
        sides = _sides(sizes, text)
        height = sizes.take(_OWN_HEIGHT)
        # Our cup with four sides has a rim and no handle.
        if sides is None or WITH_HANDLE.search(text) or NO_RIM.search(text):
            return None
        design = _open_box(*sides, height, 8 if flat else 90)
        if flat:
            design.data["summary"] = "A coaster with four sides and a raised rim."
        return design
    design = _Design("cup")
    if not sizes.of_user and not flat and sizes.left:
        # A cup around a known thing, such as an egg.
        thing = sizes.take(_ACROSS, first=True) or 0
        design.put("width", None, _round_up(thing + 7))
        design.put("height", None, _round_up(min(max(thing * 0.85, 20), 90)))
        return design
    plain = bool(flat and NO_RIM.search(text))
    low = sizes.take(_OWN_HEIGHT + r"|thick") if flat else sizes.take(_OWN_HEIGHT)
    height = design.put("height", low, 5 if plain else 8 if flat else 90)
    wide = sizes.take(_ACROSS, first=True)
    if wide is None and not flat:
        return None
    design.put("width", wide, 90)
    if flat:
        design.data["summary"] = "A round coaster with a raised rim."
    if plain:
        design.drop("inside")
        design.data["summary"] = "A flat round coaster."
    if WITH_HANDLE.search(text):
        if flat or height < 40:
            return None
        _add_handle(design, height)
    return design


def _add_handle(design: _Design, height: float) -> None:
    """Two bars and a grip at the right side of a round cup. The inside is cut out after them."""
    design.add("handle_reach", "Room for the fingers", 25)
    design.add("handle_width", "Width of the handle", 12)
    design.add("handle_bar", "Thickness of the handle", 7)
    design.add("handle_height", "Height of the handle", _round_up(min(height * 0.7, 75)))
    start = "width / 2 - wall / 2"
    bar = ["handle_reach + wall / 2 + handle_bar", "handle_width", "handle_bar"]
    x = f"{start} + (handle_reach + wall / 2 + handle_bar) / 2"
    low = "(height - handle_height) / 2"
    grip = ["handle_bar", "handle_width", "handle_height"]
    parts = [
        {"type": "block", "id": "handle_low", "size": bar, "at": [x, 0, low]},
        {"type": "block", "id": "handle_top", "size": bar,
         "at": [x, 0, f"{low} + handle_height - handle_bar"]},
        {"type": "block", "id": "handle_grip", "size": grip,
         "at": ["width / 2 + handle_reach + handle_bar / 2", 0, low]},
    ]  # fmt: skip
    design.data["features"][1:1] = parts
    design.data["summary"] = "A round cup with a handle, closed at the bottom and open on top."


def _box(sizes: _Sizes, facts: Understanding, text: str) -> _Design | None:
    if re.search(r"fits?\b|passt|passen|for (?:\w+ ){0,3}\d", text, re.IGNORECASE):
        return None  # room for a thing, which the AI must think about
    within = re.search(r"\binner|\binside|\binnen|פנימי|מבפנים", text, re.IGNORECASE)
    wall = sizes.take(r"wall")
    height = sizes.take(r"height|high|tall")
    one, two = sizes.take("", first=True), sizes.take("", first=True)
    height = height or sizes.take("", first=True)
    if one is None or two is None:
        return None
    design = _open_box(one, two, height, 25)
    design.put("wall", wall, 2.5)
    if within:
        outside = ["width + 2 * wall", "depth + 2 * wall", "height + wall"]
        design.data["features"][0]["size"] = outside
        for parameter in design.data["parameters"][:3]:
            parameter["label"] += " inside"
        design.data["assumptions"] = ["The sizes are measured inside."]
    if asks_hole(text):
        design.add("drain_diameter", "Drain holes", 5)
        design.add("drain_spacing", "Distance of the drain holes", _round_up(min(one, two) / 4))
        spots = [[f"{i} * drain_spacing", f"{j} * drain_spacing"] for j in (-1, 1) for i in (-1, 1)]
        drain = {"type": "hole", "id": "drain_holes", "on": "inside.inner_bottom"}
        design.data["features"].append(
            drain | {"at": [*spots, [0, 0]], "diameter": "drain_diameter"}
        )
        design.data["summary"] = "An open tray with holes in the bottom."
    if WITH_FEET.search(text):
        design.add("foot_diameter", "Width of each foot", 8)
        design.add("foot_height", "Height of the feet", 4)
        across, deep = (f"({side} / 2 - foot_diameter)" for side in ("width", "depth"))
        spots = [[f"{i}{across}", f"{j}{deep}"] for i in ("-", "") for j in ("-", "")]
        feet = {"type": "boss", "id": "feet", "on": "body.bottom", "at": spots}
        design.data["features"].append(
            feet | {"diameter": "foot_diameter", "height": "foot_height"}
        )
        design.data["summary"] = design.data["summary"].rstrip(".") + ", on four feet."
    return design


_NEWTONS = {"N": 1.0, "kg": 9.81, "g": 0.00981, "lb": 4.448}


def _hook(sizes: _Sizes, facts: Understanding, text: str) -> _Design | None:
    count = count_before(text, HOOKS) or 1
    screws = said_count(facts.screws[0], text) if facts.screws else None
    design = _Design("coat_hook")
    newtons = facts.load.value * _NEWTONS[facts.load.unit] if facts.load else 0
    newtons /= count  # the load is for all hooks together
    # An arm of 40 x 8 mm bends with about 10 MPa at this width.
    wide = _round_up(max(18.0, 0.35 * newtons), 2)
    if count == 1:
        for name, words, usual, least, most in (
            ("width", r"wid|broad", wide, 14, 60),
            ("reach", r"length|depth|reach|long|deep", 40, 25, 80),
            ("height", r"height|high|tall", 70, 60, 200),
        ):
            if name == "height" and screws and screws > 2:
                # One screw below the other, all of them above the arm.
                usual = least = 45 + 16 * (screws - 1)
                design.put("hole_gap", None, 16)
            value = design.put(name, sizes.take(words), usual)
            if not least <= value <= most:
                return None
    if (
        sizes.left
        or count > 8
        or (count > 1 and wide > 40)
        or (count > 1 and screws not in {None, 2})
    ):
        return None
    if count > 1:
        design.put("width", None, wide)
        design.add("spacing", "Distance between the hooks", max(35.0, wide + 17))
        design.put("height", None, 50)
        design.feature("wall_plate")["size"][0] = f"{count} * spacing"
        first = f"-{(count - 1) / 2:g} * spacing"
        for name in ("arm", "tip"):
            design.feature(name)["at"][0] = first
        where = next(i for i, f in enumerate(design.data["features"]) if f["id"] == "inner_corner")
        row = {
            "type": "linear_pattern",
            "id": "hooks",
            "of": ["arm", "tip", "inner_corner"],
            "axis": "x",
            "count": count,
            "spacing": "spacing",
        }
        design.data["features"].insert(where + 1, row)
        design.feature("screw_holes")["at"] = [
            [f"{sign}{(count - 1) / 2:g} * spacing", "height / 2 - hole_top"] for sign in ("-", "")
        ]
        design.data["summary"] = f"A wall plate with {count} hooks in a row."
    elif screws and screws != 2:
        rise = [f"height / 2 - hole_top - {i} * hole_gap" for i in range(screws)]
        design.feature("screw_holes")["at"] = [[0, place] for place in rise]
    for feature in design.data["features"]:
        if feature["type"] == "hole":
            feature["for_screw"] = facts.screws[0].size if facts.screws else "M4"
    return design


_JOINS = r"\bjoin|connect|corner|right angle|verbind|eckwinkel|חיבור|לחבר|מחבר"
_SHELF = r"(?<!book)shel(?:f|ves)|regal|מדף"
_WALL = r"\bwall\b|\bwand|(?<!\w)[בל]?קיר"
_NOT_DEEP = (
    r"(?:thick|long|wide|broad|high|tall|dick|lang|breit|hoch|hohe)(?:e[srnm]?)?"
    r"|עובי|אורך|רוחב|גובה"
)
_NOUN = r"(?:wall|shelf|wand|regal(?:brett)?|מדף|קיר)(?![- ](?:bracket|winkel|konsole))"
_OF_THE_SHELF = re.compile(
    rf"(?:{_NOT_DEEP}) {_NOUN}\b"
    rf"|{_NOUN}\W+(?:(?:that|which|is|of|with|a|die|das|ist|mit)\W+){{0,3}}{NUMBER}\W*(?:mm|cm|m|in)\W+"
    rf"(?:{_NOT_DEEP})\b|{_NOUN}\W+ב(?:{_NOT_DEEP})",
    re.IGNORECASE,
)
""" "A bracket for a 10 mm thick shelf": a size of something else"""
_SCREW = r"(?:screws?|bolts?|schrauben?|ברגים|בורג)"
_OWN_NAME = (
    r"(?:(?:long |lang\w* )?arm|deep|depth|wide|width|high|height|tall|thick|tief|breit|hoch|dick"
    r"|עומק|רוחב|גובה|עובי)"
)
""" "M4 screws, 80 mm deep" is about the bracket, "M4 screws, 40 mm" about the screws"""
_LONG_SCREWS = re.compile(
    rf"{_SCREW}.{{0,25}}?(?:\blong\b|\blength|\blang\b|\blänge|אורך)"
    rf"|{NUMBER}\W*(?:mm|cm|in)\W+(?:(?:long|lange)\W+)?(?:M ?\d+\W+)?{_SCREW}"
    rf"|{_SCREW}\W+(?:\d\W+)?(?:M ?\d+\W+)?(?:(?:with|of|mit|von|à)\W+)?"
    rf"{NUMBER}\W*(?:mm|cm|in)\b(?!\W+{_OWN_NAME})",
    re.IGNORECASE,
)
_SEVERAL = re.compile(
    r"(?:\d|\btwo|\bthree|\bfour|\bseveral|\bzwei|\bdrei|\bvier) (?:\w+[- ]){0,2}?"
    r"(?:brackets|\w*winkel|\w*konsolen)\b",
    re.IGNORECASE,
)
_TO_THE_SHELF = re.compile(
    rf"(?:{_SCREW}|holes?|löcher|\d|two|three|four|one|zwei|drei|vier) "
    r"(?:(?:for|für) (?:the|a|my|das|mein|ein) (?:shelf|regal)|למדף)",
    re.IGNORECASE,
)
_OF_A_SCREW = re.compile(r"screw|bolt|hole|head|dist|spac|gap|apart|from|between", re.IGNORECASE)
_DEGREES = re.compile(r"(?<![\d.,])(?!90\b)\d+(?:[.,]\d+)?[ -]?(?:degrees?\b|°|grad\b|מעלות)", re.I)
_SOME_HOLES = re.compile(r"\bholes?\b|\bloch\b|löcher|חורים?", re.IGNORECASE)


def _bracket(sizes: _Sizes, facts: Understanding, text: str) -> _Design | None:
    """A wall bracket, a support under a shelf, or the plain angle that joins two things."""
    if _DEGREES.search(text) or (_SOME_HOLES.search(text) and not facts.screws):
        return None
    if re.search(_JOINS, f"{text} {facts.task}", re.IGNORECASE):
        return _angle(sizes, facts, text)
    if facts.load and facts.load.direction != "down":
        return None
    if more_than_a_bracket(text):
        return None
    if any(p.search(text) for p in (_SEVERAL, _OF_THE_SHELF, _LONG_SCREWS, _TO_THE_SHELF)):
        return None
    thick = any(re.search(r"thick|wall", name) for name, _ in sizes.left)
    if thick and re.search(rf"{_NOUN}\b", text, re.IGNORECASE):
        return None  # the thickness of the bracket, or of the shelf
    if any(_OF_A_SCREW.search(name) for name, _ in sizes.left):
        return None
    if re.search(_SHELF, text, re.IGNORECASE):
        return _shelf_bracket(sizes, facts, text)
    if facts.load or re.search(_WALL, text, re.IGNORECASE):
        return _wall_bracket(sizes, facts, text)
    return None


def _screws_of(facts: Understanding, text: str) -> tuple[str, int, float]:
    """Size and number of the screws, and the width of a screw head."""
    size = facts.screws[0].size if facts.screws else "M4"
    count = (said_count(facts.screws[0], text) if facts.screws else None) or 2
    return size, count, _round_up(2.2 * float(size[1:]))


def _wall_bracket(sizes: _Sizes, facts: Understanding, text: str) -> _Design | None:
    """The bracket of the gallery. The load decides about its thickness."""
    size, count, head = _screws_of(facts, text)
    design = _Design("wall_bracket")
    values: dict[str, float] = {}
    for name, words, usual, least, most in (
        ("width", r"wid|broad", 60, 40, 150),
        ("height", r"height|high|tall", 60, 50, 150),
        ("depth", r"depth|deep|length|long|reach|arm", 50, 30, 150),
    ):
        values[name] = design.put(name, sizes.take(words), usual)
        if not least <= values[name] <= most:
            return None
    newtons = facts.load.value * _NEWTONS[facts.load.unit] if facts.load else 50
    thick = _round_up(0.5 * (newtons * values["depth"] / values["width"]) ** 0.5 * 1.55, 0.5)
    thick = design.put("thickness", sizes.take(r"thick|wall"), max(4, thick))
    if sizes.left or count not in {2, 3, 4} or not 3 <= thick <= 12:
        return None
    design.put("rib_thickness", None, thick)
    edge = design.put("hole_edge", None, max(12, _round_up(thick + head / 2 + 2)))
    top = design.put("hole_top", None, max(10, head / 2 + 5))
    low = _round_up(thick + head / 2 + 8)
    if values["width"] < 2 * edge + head or values["height"] < top + low + head:
        return None
    design.put("hole_diameter", None, CLEARANCE[size][1])
    holes = design.feature("screw_holes")
    holes["for_screw"] = size
    if count > 2:
        design.add("hole_low", "Lower hole to lower end", low)
        down = "hole_low - height / 2"
        sides = [spot[0] for spot in holes["at"]] if count == 4 else [0]
        holes["at"] += [[side, down] for side in sides]
    words = {2: "two", 3: "three", 4: "four"}[count]
    design.data["summary"] = f"A wall bracket with a rib on its left side and {words} screw holes."
    return design


def _shelf_bracket(sizes: _Sizes, facts: Understanding, text: str) -> _Design | None:
    """The support of the gallery, under a shelf."""
    size, count, head = _screws_of(facts, text)
    design = _Design("shelf_support")
    design.drop("shelf_holes")
    design.data["parameters"] = [p for p in design.data["parameters"] if p["id"] != "shelf_hole"]
    depth = design.put("depth", sizes.take(r"depth|deep|length|long|reach|arm"), 150)
    if not 80 <= depth <= 250:
        return None
    height = design.put("height", sizes.take(r"height|high|tall"), _round_up(0.66 * depth + 10))
    newtons = facts.load.value * _NEWTONS[facts.load.unit] if facts.load else 100
    # The web stands on one side, so a short arm bends sideways nearly as much as a long one.
    needed = max(0.05 * (newtons * depth) ** 0.5, 0.66 * newtons**0.5)
    thick = max(6, _round_up(needed, 0.5))
    thick = design.put("thickness", sizes.take(r"thick"), thick)
    width = design.put("width", sizes.take(r"wid|broad"), 40)
    web = design.put("web", None, max(5, _round_up(0.75 * thick, 0.5)))
    lower = design.put("lower_hole", None, max(15, head / 2 + 8))
    upper = design.put("upper_hole", None, _round_up(thick + head + 14))
    fits = 60 <= height <= 250 and 4 <= thick <= 12
    wide = width - web >= head + 8 and width <= 80
    if sizes.left or count != 2 or not fits or not wide or height < lower + upper + head:
        return None
    design.put("hole_diameter", None, CLEARANCE[size][1])
    design.feature("wall_holes")["for_screw"] = size
    design.data["summary"] = (
        "An arm under the shelf with a large side web, two holes for wall screws and none for "
        "the shelf."
    )
    design.data["assumptions"] = ["The shelf lies on the arm and is not screwed to it."]
    if facts.load:
        design.data["assumptions"].append("One bracket carries the whole load alone.")
    return design


def _angle(sizes: _Sizes, facts: Understanding, text: str) -> _Design | None:
    """Only the plain angle that joins two things."""
    count = (said_count(facts.screws[0], text) if facts.screws else None) or 4
    if sizes.left or facts.load or count not in {2, 4, 6}:
        return None
    size = facts.screws[0].size if facts.screws else "M4"
    head = _round_up(2.2 * float(size[1:]))
    each = count // 2
    holes: list[dict[str, Any]] = []
    for name, face in (
        ("floor_holes", "body.inner_floor"),
        ("wall_holes", "body.inner_wall"),
    ):
        spots = [
            [f"{i - (each - 1) / 2:g} * hole_distance" if each > 1 else 0, 0] for i in range(each)
        ]
        hole = {"type": "hole", "id": name, "on": face, "at": spots}
        holes.append(hole | {"diameter": "hole_diameter", "for_screw": size})
    design = _Design("plate")
    design.data |= {
        "name": "Corner bracket",
        "summary": f"An angle with {each} screw hole{'s' * (each > 1)} in each side.",
        "parameters": [],
        "fixed_faces": [],
        "load_faces": [],
        "assumptions": ["Both sides of the angle have the same length."],
    }
    design.add("width", "Width", each * (head + 12))
    design.add("leg", "Length of each side", max(40, 2 * head + 20))
    design.add("thickness", "Thickness", 5)
    design.add("hole_diameter", "Screw holes", CLEARANCE[size][1])
    if each > 1:
        design.add("hole_distance", "Distance of the holes side by side", head + 12)
    body = {"type": "profile", "id": "body", "shape": "l", "width": "width", "depth": "leg"}
    design.data["features"] = [body | {"height": "leg", "thickness": "thickness"}, *holes]
    return design


_MAKERS: dict[Shape, Maker] = {
    "bracket": _bracket,
    "cap": _cap,
    "lid": _lid,
    "plug": _plug,
    "adapter": _adapter,
    "round": _round,
    "wedge": _wedge,
    "foot": _foot,
    "knob": _knob,
    "handle": _handle,
    "divider": _divider,
    "clip": _clip,
    "stand": _stand,
    "rack": _rack,
    "cup": _cup,
    "box": _box,
    "hook": _hook,
}


def usual_design(facts: Understanding, text: str) -> dict[str, Any] | None:
    """A draft from our own design, or None when the text asks for anything else.

    Every number of the user must have found its place in it.
    """
    maker = _MAKERS.get(facts.shape)
    if maker is None or (facts.max_size and facts.shape != "knob"):
        return None
    if asks_rounding(text) or words_left(facts, text):
        return None
    if is_square(text) and facts.shape not in {"cap", "lid", "plug", "cup", "box"}:
        return None
    if asks_sunk(text) and facts.shape != "foot":
        return None
    middle = facts.shape == "cap" and MIDDLE_HOLE.search(text)
    if asks_hole(text) and not middle and facts.shape not in {"box", "plug", "rack"}:
        return None
    if facts.shape == "cap" and facts.screws:
        return None
    if len(facts.screws) > 1:
        return None
    sizes = _Sizes(facts, text)
    usual = None if sizes.left or facts.shape in {"stand", "hook", "box"} else known_thing(text)
    if usual:
        sizes.left = list(usual[1].items())
    design = maker(sizes, facts, text)
    if design is None or (sizes.left and not usual):
        return None
    if usual:
        for parameter in design.data["parameters"]:
            parameter["asked"] = "no"
        design.data["assumptions"].append(about_thing(text))
    elif _number_left(design.data, facts, text):
        return None
    design.data["name"] = honest_name(name_from(facts.task)) or design.data["name"]
    return design.data


def _number_left(data: dict[str, Any], facts: Understanding, text: str) -> bool:
    """True when the text names a length that nobody has understood."""
    known = {round(s.mm, 2) for s in checked_sizes(facts, text)}
    known |= {round(p["value"], 2) for p in data["parameters"] if p["asked"] == "exact"}
    known |= {round(v, 2) for v in largest_size(facts.max_size, text) or ()}
    known |= {round(screw.diameter, 2) for screw in screw_sizes(text)}
    if three := triple(text):
        # The height of the box itself does not matter for its lid.
        known |= {round(three.height, 2)} if facts.shape == "lid" else set()
    readings: dict[int, bool] = {}
    for mention in mentions(text):
        if mention.absolute and mention.unit:
            fits = round(mention.value * MM_PER[mention.unit], 2) in known
            readings[mention.start] = fits or readings.get(mention.start, False)
    return not all(readings.values())


def name_from(task: str) -> str:
    """ "A cap for a chair leg with an outer diameter of 25 mm." -> "Cap for a chair leg" """
    text = re.sub(r"^(?:make |create |design )?(?:an?|the) ", "", task.strip(), flags=re.IGNORECASE)
    # "A disc of 50 mm diameter" and "a washer, 2 mm in thickness"
    text = re.sub(
        rf"\s(?:of |, ?)?{NUMBER}(?:\s?[x×]\s?{NUMBER}){{0,3}} ?(?:mm|cm) (?:in )?"
        r"(?:diameter|thickness|width|height|length|depth)\b",
        "",
        text,
        flags=re.IGNORECASE,
    )
    # "Screw cap for a 30 mm bottle": without its size, the name keeps the bottle.
    text = re.sub(
        rf"\s{NUMBER}(?:\s?[x×]\s?{NUMBER}){{0,3}}[ -]?(?:mm|cm|inch|in)\b"
        r"(?: wide| thick| long)?"
        r"(?=\s[a-z])",
        "",
        text,
    )
    text = re.sub(r"\ban (?=(?:round|square|flat|[bcdfgjklmnpqrstvwxz])[a-z])", "a ", text)
    text = re.split(
        r"[,.;(]|(?<!-)\b(?:with|that|which|measuring|having|of \d|is|are|using|mounted|secured"
        r"|whose|where)\b"
        r"|\b(?:the |its )?(?:outer|inner) diam|\s\d",
        text,
        maxsplit=1,
    )[0]
    # "A box 150 x 60 mm and 60 mm high" leaves "box and high".
    text = re.sub(r"(?:\s+(?:and|by|x))?\s+(?:high|tall|wide|deep|thick|long)\s*$", "", text)
    text = re.sub(r"(?:\s+(?:for|of|a|an|the|to|in|on|at|and|by|from|over|into))+\s*$", "", text)
    text = text.strip()
    return text[:1].upper() + text[1:] if 2 < len(text) <= 60 else ""
