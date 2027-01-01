"""The sentence that the user reads about a part, written from the built part and its recipe.

No sentence of an AI is used here. A small model gladly writes "with five open slots" about a plain
block. So every word comes from our own lists, every number from the finished solid or from a
feature that is really there.
"""

from __future__ import annotations

import re
from collections import Counter
from collections.abc import Sequence
from typing import Any

import numpy as np

from part_whisper.ai.facts import mentions_material
from part_whisper.ai.layout import Layout, lay_out
from part_whisper.ai.scan import Scan, look_along
from part_whisper.ai.usual import name_from
from part_whisper.ai.wording import without_claims
from part_whisper.contracts import BuildResult
from part_whisper.recipe.formula import evaluate
from part_whisper.recipe.schema import (
    Block,
    Boss,
    Extrude,
    Hole,
    Hollow,
    Pocket,
    Profile,
    Recipe,
    Rib,
    Slot,
)

MOST_NAMES = 5
_NAMES = (
    "foot|divider|base|floor|wall|plate|board|panel|shelf|post|pole|rod|arm|tip|bridge|peg|lip|rim"
    "|edge|ring|hub|sleeve|tube|bar|block|stem|flange|step|leg|rib|body|front|back|side|top|bottom|cone|disc"
    "|strip|rail|tray|box|cup|pin|column|roof|tongue|socket|collar|neck|tab|stop|fin|corner"
)
"""Words for pieces that say where or what they are, and promise nothing"""
_FIRST = re.compile(
    r"^(?:front|back|side|top|bottom|upper|lower|left|right|middle|outer|inner|cross)$"
)
_LAST = re.compile(rf"^(?:{_NAMES})s?$")
_SHAPES = {"cylinder": "round piece", "revolve": "cone", "rib": "rib", "boss": "raised ring"}


def _plural(count: int, word: str) -> str:
    if count == 1:
        article = "an" if word[0] in "aeiou" else "a"
        return f"{article} {word}"
    many = {
        "foot": "feet",
        "shelf": "shelves",
        "box": "boxes",
        "body": "bodies",
        "recess": "recesses",
        "cross": "crosses",
    }
    head, _, last = word.rpartition(" ")
    last = many.get(last, last if last.endswith("s") else f"{last}s")
    return f"{count} {head} {last}".replace("  ", " ") if head else f"{count} {last}"


def _word(feature: Any, size: Sequence[float]) -> str:
    """The name of a body from our own list, or its shape."""
    words = [w for w in re.split(r"[_\d]+", feature.id) if w]
    if words and _LAST.match(words[-1]):
        last = words[-1] if words[-1] in {"cross"} else re.sub(r"(?<!s)s$", "", words[-1])
        first = [w for w in words[:-1] if _FIRST.match(w)][-1:]
        return " ".join([*first, last])
    if isinstance(feature, Block | Extrude):
        low, middle, high = sorted(size)
        if low < 0.35 * middle:
            return "flat piece"
        return "bar" if middle < 0.35 * high else "block"
    if isinstance(feature, Profile):
        return f"{feature.shape.upper()}-shaped piece"
    if isinstance(feature, Boss) and feature.hole_diameter is None:
        return "round post"
    return _SHAPES.get(feature.type, "piece")


def _list(items: list[str]) -> str:
    if len(items) < 2:
        return "".join(items)
    return f"{', '.join(items[:-1])} and {items[-1]}"


def _mm(value: float) -> str:
    return f"{round(value, 1):g}"


def _bodies(recipe: Recipe, layout: Layout) -> list[str]:
    found: Counter[str] = Counter()
    values = recipe.values()
    for feature in recipe.features:
        adds = getattr(feature, "operation", None) == "add" or isinstance(feature, Rib | Boss)
        if not adds:
            continue
        size = [1.0, 1.0, 1.0]
        if isinstance(feature, Block):
            size = [evaluate(side, values) for side in feature.size]
        found[_word(feature, size)] += layout.copies.get(feature.id, 1)
    # "A front arm, a right arm, a back arm and a left arm" are four arms.
    last = Counter(word.split()[-1] for word in found)
    short: Counter[str] = Counter()
    for word, count in found.items():
        short[word.split()[-1] if last[word.split()[-1]] > 2 else word] += count
    return [_plural(count, word) for word, count in short.items()]


def _holes(recipe: Recipe, built: BuildResult) -> list[str]:
    """Round holes as they were found in the finished solid."""
    if built.measurements is None:
        return []
    features = {f.id: f for f in recipe.features}
    screws: Counter[str] = Counter()
    plain: list[float] = []
    for hole in built.measurements.holes:
        feature = features.get(hole.feature)
        if isinstance(feature, Hole) and feature.for_screw:
            screws[feature.for_screw] += 1
        elif feature is None or not feature.id.endswith("inside"):
            plain.append(round(hole.diameter, 1))
    found = [f"{_plural(count, 'hole')} for {size} screws" if count > 1 else f"a hole for an "
             f"{size} screw" for size, count in screws.items()]  # fmt: skip
    if plain:
        sizes = sorted(set(plain))
        shown = _list([_mm(size) for size in sizes[:6]])
        found.append(f"{_plural(len(plain), 'round hole')} of {shown} mm")
    return found


_OPENING = re.compile(r"slot|notch|groove|channel|slit|cut|tooth|teeth|gap|open")


def _seen(cut: Block, values: dict[str, float], scan: Scan) -> tuple[str, str] | None:
    """What a block that is taken away leaves in the finished part: an opening with a closed edge,
    or a slot that is open at a side. None when a look through it does not tell."""
    size = np.array([evaluate(side, values) for side in cut.size])
    at = np.array([evaluate(place, values) for place in cut.at])
    low = np.maximum(at - size * (0.5, 0.5, 0.0), scan.low)
    high = np.minimum(at + size * (0.5, 0.5, 1.0), scan.high)
    centre = (low + high) / 2
    free, closed = [], []
    for axis in range(3):
        across = [i for i in range(3) if i != axis]
        runs = scan.material(axis, centre[None, across])[0]
        if not runs:
            free.append(axis)
        elif any(b <= centre[axis] for _, b in runs) and any(a >= centre[axis] for a, _ in runs):
            closed.append(axis)
    if any(high[i] - low[i] < 0.99 * size[i] for i in closed):
        return None  # it only trims the outside
    if len(free) == 1 and len(closed) == 2:
        return "rectangular opening", " x ".join(_mm(float(size[i])) for i in closed) + " mm"
    if len(closed) == 1:
        return "open slot", f"{_mm(float(size[closed[0]]))} mm wide"
    return None


def _openings(recipe: Recipe, layout: Layout, built: BuildResult | None) -> list[str]:
    """Slots, pockets, and blocks that are taken away."""
    found: dict[tuple[str, str], int] = {}
    values = recipe.values()
    scan = Scan.of(built.mesh) if built and built.mesh else None
    for feature in recipe.features:
        number = layout.copies.get(feature.id, 1)
        if isinstance(feature, Slot):
            size = f"{_mm(evaluate(feature.width, values))} mm wide"
            key = ("slot", size)
        elif isinstance(feature, Pocket):
            across = [evaluate(side, values) for side in feature.size]
            key = ("rectangular opening" if feature.depth == "through" else "recess",
                   f"{_mm(across[0])} x {_mm(across[1])} mm")  # fmt: skip
        elif isinstance(feature, Block) and feature.operation == "cut":
            if feature.id.endswith("inside"):
                continue
            if scan and (key := _seen(feature, values, scan)):
                found[key] = found.get(key, 0) + number
                continue
            sides = [(str(side), evaluate(side, values)) for side in feature.size]
            own = re.sub(r"_\d+$", "", feature.id)
            wide = next((v for text, v in sides if f"{own[:20]}_width" in text), None)
            name = "open slot" if _OPENING.search(feature.id) else "cutout"
            key = (name, f"{_mm(min(v for _, v in sides) if wide is None else wide)} mm wide")
        elif isinstance(feature, Extrude) and feature.operation == "cut":
            corners = [feature.outline.start, *(s.to for s in feature.outline.segments)]
            if len(corners) != 6:
                continue
            across = [evaluate(u, values) for u, _ in corners]
            key = ("hexagonal hole", f"{_mm(max(across) - min(across))} mm across its flats")
        else:
            continue
        found[key] = found.get(key, 0) + number
    return [f"{_plural(count, name)}, {size}," for (name, size), count in found.items()]


def _hollow(recipe: Recipe, built: BuildResult | None) -> str:
    """What a look through the finished part shows."""
    carved = any(isinstance(f, Hollow) or f.id.endswith("inside") for f in recipe.features)
    ends = look_along(built, 2) if built and carved else None
    if ends is None:
        return ""
    # Slots in the floor let light through, but the part has a floor.
    floor = any(
        getattr(f, "on", "").endswith(".bottom") and isinstance(f, Slot) for f in recipe.features
    )
    if not floor and (ends.open > 0.05 or _middle_is_free(recipe, built)):
        return "open from end to end"
    return "hollow" if ends.hollow or floor else ""


def _middle_is_free(recipe: Recipe, built: BuildResult | None) -> bool:
    """A narrow spout lets only the line through the very middle pass. A drain hole there does not
    make a box a tube."""
    if built is None or built.mesh is None:
        return False
    drilled = {f.id for f in recipe.features if isinstance(f, Hole) and not f.id.endswith("inside")}
    for hole in built.measurements.holes if built.measurements else []:
        near = np.hypot(hole.position[0], hole.position[1]) < hole.diameter / 2
        if near and abs(hole.axis[2]) > 0.99 and hole.feature in drilled:
            return False
    return not Scan.of(built.mesh).material(2, np.zeros((1, 2)))[0]


_BEFORE = re.compile(r"^(?:small|large|big|simple|custom|3d[- ]printed|printed)\s+", re.IGNORECASE)


_LONELY = re.compile(r"\b(?:out of|of|in|from) (?=(?:for|to|on|with|and|or)\b)", re.IGNORECASE)
"""What stays of a "sign plate of plastic for a door" without its material"""


def _claims(name: str) -> bool:
    return without_claims(f"{name} for that thing.") != f"{name} for that thing."


def part_name(task: str, fallback: str = "Part") -> str:
    """What the user wants to make, without praise and without a material."""
    task = re.sub(r"\b(NEMA|VESA|CR|AA|AAA) (?=\d)", "\\1\xad", task)  # no cut at this number
    first = re.split(
        r"\b(?:made|from|joining|that|consisting|featuring|converting)\b", task, maxsplit=1
    )[0]
    # A long task is cut at a word, so that the part still has a name.
    name = name_from(first) or name_from(first[:58].rpartition(" ")[0])
    name = name.replace("\xad", " ")
    words = [w for w in name.split() if not mentions_material(w)]
    name = " ".join(words)
    name = _LONELY.sub("", name)
    if not name or _claims(name):
        # "Clip to hold a tube" promises something, "clip" does not.
        name = name_from(re.split(r"\b(?:to|for|for holding)\b", name, maxsplit=1)[0])
        if not name or _claims(name):
            return fallback
    name = _BEFORE.sub("", name)
    return name[:1].upper() + name[1:]


def describe(recipe: Recipe, built: BuildResult | None, name: str | None = None) -> str:
    """One sentence about the built part."""
    name = name or recipe.name
    layout = lay_out(recipe)
    made = built.measurements if built and built.ok else None
    size = made.size if made else layout.size
    text = f"{name}, {' x '.join(_mm(side) for side in size)} mm"
    bodies = _bodies(recipe, layout)
    openings = _openings(recipe, layout, built)
    if built:
        openings = [*_holes(recipe, built), *openings]
    parts = []
    if len(bodies) > 1 or (bodies and bodies[0].split(" ", 1)[0].isdigit()):
        shown = bodies if len(bodies) <= MOST_NAMES else bodies[:MOST_NAMES]
        parts.append(f"made of {_list(shown)}{' and more' if len(bodies) > MOST_NAMES else ''}")
    if hollow := _hollow(recipe, built):
        parts.append(hollow)
    if openings:
        parts.append(f"with {_list(openings[:4]).rstrip(',')}".replace(", and", " and"))
    elif not parts:
        parts.append("solid, without holes")
    return f"{', '.join([text, *parts])}."


def with_size(sentence: str, recipe: Recipe, built: BuildResult | None) -> str:
    """Our own sentence about a usual thing, and its measured size."""
    made = built.measurements if built and built.ok else None
    size = made.size if made else lay_out(recipe).size
    return f"{sentence.rstrip('.')}, {' x '.join(_mm(side) for side in size)} mm."


_SIZE = re.compile(r", \d+(?:\.\d+)?(?: x \d+(?:\.\d+)?){2} mm(?=[,.])")


def refreshed(recipe: Recipe, built: BuildResult | None, before: str | None = None) -> str:
    """The sentence after a slider or a wish has changed the part. `before` is the old sentence,
    when the recipe has lost it. A sentence that our code has not
    written, as in old files, stays."""
    old = before or recipe.summary
    match = _SIZE.search(old)
    if match is None:
        return recipe.summary
    if old.startswith(f"{recipe.name},") and match.start() == len(recipe.name):
        return describe(recipe, built)
    return with_size(_SIZE.sub("", old) if recipe.summary == old else recipe.name, recipe, built)


__all__ = ["describe", "part_name", "refreshed", "with_size"]
