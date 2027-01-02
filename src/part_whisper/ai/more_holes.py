"""Our own answer to "add two more screw holes": the same holes mirrored to the other side.

Small models often put them on top of the old ones. The normal checks of a change still decide, and
when no place is good, the AI gets the message as before.
"""

from __future__ import annotations

import re
from collections.abc import Iterator

from part_whisper.ai.edits import ChangeFeature, Edit
from part_whisper.recipe.schema import Hole, Recipe

_MORE = re.compile(
    r"(?:please |can you |could you |bitte )*(?:add|make|drill|put|füge?) (?:in )?"
    r"(?P<count>\d{1,2}|an?|another|one|two|three|four|ein|zwei|drei|vier)"
    r"(?: more| additional| extra| further| weitere[srn]?| zusätzliche[srn]?| mehr)*"
    r"(?: (?P<size>M\d{1,2}))?"
    r"[ -](?:screw[ -]?holes?"
    r"|schraub(?:en)?l(?:o|ö)ch(?:er)?)(?: more| hinzu| dazu| please)*[.! ]*",
    re.IGNORECASE,
)
_COUNTS = {
    "two": 2, "three": 3, "four": 4, "zwei": 2, "drei": 3, "vier": 4,
}  # fmt: skip


def more_screw_holes(recipe: Recipe, text: str) -> Iterator[Edit]:
    """Changes worth a try, the best first. Nothing for any other message."""
    found = _MORE.fullmatch(text.strip())
    holes = [f for f in recipe.features if isinstance(f, Hole) and f.for_screw]
    if not found or len(holes) != 1:
        return
    word = found["count"].lower()
    count = int(word) if word.isdecimal() else _COUNTS.get(word, 1)
    (hole,) = holes
    if found["size"] and found["size"].upper() != hole.for_screw:
        return
    spots = [(str(x), str(y)) for x, y in hole.at]
    if count == len(spots):
        for turn_x, turn_y in ((False, True), (True, False), (True, True)):
            new = [(f"-({x})" if turn_x else x, f"-({y})" if turn_y else y) for x, y in spots]
            yield _with(hole, [*spots, *new])
    elif count == 1 and len(spots) == 2:
        (x1, y1), (x2, y2) = spots
        yield _with(hole, [*spots, (f"(({x1}) + ({x2})) / 2", f"(({y1}) + ({y2})) / 2")])


def _with(hole: Hole, spots: list[tuple[str, str]]) -> Edit:
    feature = hole.model_dump() | {"at": spots}
    change = ChangeFeature.model_validate({"op": "change_feature", "feature": feature})
    return Edit(wish="change", operations=[change], message="")
