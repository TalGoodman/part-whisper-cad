"""The plan of a part: which pieces it is made of, and what is cut out of them.

A small model names pieces well and is bad at coordinates. So it writes no coordinates and no
formulas here. It says "a round peg on the front of the board, four in a row", and `pieces.py` works
out the places. Everything in a plan is checked here: known words, sizes within limits, short lists,
and pieces that only build on earlier ones, so that no chain of references is endless.
"""

from __future__ import annotations

import re
from typing import Annotated, Any, Literal

from pydantic import Field, PrivateAttr, model_validator

from part_whisper.ai.facts import Answer

Side = Literal["top", "bottom", "front", "back", "left", "right", "inside", "center"]
CutSide = Literal["top", "bottom", "front", "back", "left", "right"]
Form = Literal["block", "round", "cone", "hexagon", "wedge", "point", "rib"]
Inside = Literal["solid", "open_top", "open_bottom", "open_both"]
Place = Literal[
    "middle", "front_edge", "back_edge", "left_edge", "right_edge", "top_edge", "bottom_edge"
]
CutKind = Literal["round_hole", "screw_hole", "slot", "rectangle", "groove"]
Arrange = Literal["middle", "row", "two_sides", "corners", "circle", "grid"]
OpenAt = Literal["none", "front", "back", "left", "right", "top", "bottom"]

MOST_PIECES = 12
MOST_CUTS = 12
MOST_COUNT = 60
Length = Annotated[float, Field(gt=0, le=2000, allow_inf_nan=False)]
Word = Annotated[str, Field(min_length=1, max_length=40)]
Phrase = Annotated[str, Field(max_length=200)]


def as_id(text: str) -> str:
    """ "Wall plate" -> wall_plate: the form that names of features have in a recipe."""
    name = re.sub(r"[^a-z0-9]+", "_", text.lower()).strip("_")[:24].strip("_")
    return name if name[:1].isalpha() else f"piece_{name}".strip("_")


class Piece(Answer):
    """One simple solid. Width is x, depth is y and height is z, also for pieces that lie."""

    id: Word
    shape: Form
    width: Length
    depth: Length
    height: Length
    top_width: Length | None = None
    inside: Inside = "solid"
    wall: Length | None = None
    thing_inside: Length | None = None
    """Width of the thing that this piece goes around, such as the tube under a cap"""
    goes_into: Length | None = None
    """Width of the opening that this piece goes into"""
    on: Word | None = None
    side: Side = "top"
    place: Place = "middle"
    count: Annotated[int, Field(ge=1, le=MOST_COUNT)] = 1
    arrange: Arrange = "middle"
    spacing: Length | None = None
    _room: tuple[float | None, float | None] | None = PrivateAttr(default=None)
    """Width and depth of the inside, when the user has named the inside. Set by our own code"""
    _walls: int = PrivateAttr(default=2)
    _round_ends: bool = PrivateAttr(default=False)
    _floor: bool = PrivateAttr(default=False)
    """A rim around a plate: the plate below it stays closed"""

    def make_round_ends(self) -> None:
        self._round_ends = True

    @property
    def has_round_ends(self) -> bool:
        return self._round_ends

    def keep_floor(self) -> None:
        self._floor = True

    @property
    def keeps_floor(self) -> bool:
        return self._floor

    def set_room(self, width: float | None, depth: float | None, walls: int = 2) -> None:
        self._room, self._walls = (width, depth), walls

    _inner_height: float | None = PrivateAttr(default=None)

    def set_inner_height(self, height: float) -> None:
        self._inner_height = height

    @property
    def inner_height(self) -> float | None:
        return self._inner_height

    @property
    def room(self) -> tuple[float | None, float | None]:
        return self._room or (None, None)

    @property
    def walls_around(self) -> int:
        return self._walls


class Cut(Answer):
    id: Word
    into: Word
    side: CutSide
    kind: CutKind
    widths: Annotated[list[Length], Field(min_length=1, max_length=MOST_CUTS)]
    length: Length | None = None
    depth: Length | None = None
    count: Annotated[int, Field(ge=1, le=100)] = 1
    arrange: Arrange = "middle"
    spacing: Length | None = None
    from_edge: Length | None = None
    open_at: OpenAt = "none"
    for_thing: bool = False
    """A thing of exactly this width goes in, so it needs a little room"""
    _hexagonal: bool = PrivateAttr(default=False)
    """A round hole that our own code makes hexagonal, because the text says so"""

    _at_end: str | None = PrivateAttr(default=None)
    """The end of a strip that a single hole is close to. Set by our own code"""

    def move_to_end(self, side: str) -> None:
        self._at_end = side

    @property
    def at_end(self) -> str | None:
        return self._at_end

    _goes_on: bool = PrivateAttr(default=False)
    """A hole that goes on through what touches its piece. Set by our own code"""

    _goes_everywhere: bool = PrivateAttr(default=False)
    """A hole through all pieces that lie behind it, also through both arms of a fork"""

    def go_on(self, *, everywhere: bool = False) -> None:
        self._goes_on = True
        self._goes_everywhere = self._goes_everywhere or everywhere

    @property
    def goes_everywhere(self) -> bool:
        return self._goes_everywhere

    @property
    def goes_on(self) -> bool:
        return self._goes_on

    def make_hexagonal(self) -> None:
        self._hexagonal = True

    @property
    def hexagonal(self) -> bool:
        return self._hexagonal


class Need(Answer):
    """Something without which the thing would not be what it is, and what makes it."""

    what: Phrase
    by: Word
    """The piece or cut that does it"""


class Plan(Answer):
    idea: Phrase = ""
    must_have: Annotated[list[Need], Field(max_length=8)] = Field(default_factory=list)
    pieces: Annotated[list[Piece], Field(min_length=1, max_length=MOST_PIECES)]
    cuts: Annotated[list[Cut], Field(max_length=MOST_CUTS)] = Field(default_factory=list)
    cannot: Annotated[list[Phrase], Field(max_length=6)] = Field(default_factory=list)

    @model_validator(mode="before")
    @classmethod
    def _tidy(cls, data: Any) -> Any:
        """Small slips that leave no doubt: 0 or "none" for nothing, and names with spaces."""
        if not isinstance(data, dict):
            return data
        data = dict(data)
        if isinstance(data.get("cannot"), list):
            texts = [t[:200] for t in data["cannot"] if isinstance(t, str) and t.strip()]
            data["cannot"] = texts[:6]
        if isinstance(data.get("must_have"), list):
            needs = [n for n in data["must_have"][:8] if isinstance(n, dict) and n.get("by")]
            data["must_have"] = [
                {"what": str(n.get("what", ""))[:200], "by": str(n["by"])[:40]} for n in needs
            ]
        if isinstance(data.get("idea"), str):
            data["idea"] = data["idea"][:200]
        for name in ("pieces", "cuts"):
            items = data.get(name)
            if isinstance(items, list) and len(items) <= 50:
                data[name] = [_tidy_item(item) for item in items]
        return data

    @model_validator(mode="after")
    def _references(self) -> Plan:
        seen: list[str] = []
        for index, piece in enumerate(self.pieces):
            piece.id = _free(as_id(piece.id), seen)
            if index == 0:
                piece.on = None
            elif piece.on is None:
                piece.on = seen[0]
            else:
                piece.on = as_id(piece.on)
            if piece.on == piece.id:
                raise ValueError(f"{piece.id} can't sit on itself")
            if piece.on is not None and piece.on not in seen:
                raise ValueError(f"{piece.id} sits on {piece.on}, which is no earlier piece")
            seen.append(piece.id)
        taken = list(seen)
        for cut in self.cuts:
            cut.id = _free(as_id(cut.id), taken)
            taken.append(cut.id)
            cut.into = as_id(cut.into)
            if cut.into not in seen:
                if len(seen) > 1:
                    raise ValueError(f"{cut.id} is cut into {cut.into}, which is no piece")
                cut.into = seen[0]
        for need in self.must_have:
            need.by = as_id(need.by)
        return self


def _free(name: str, taken: list[str]) -> str:
    if name not in taken:
        return name
    return next(n for n in (f"{name[:21]}_{i}" for i in range(2, 200)) if n not in taken)


_MAY_BE_EMPTY = {
    "top_width", "wall", "thing_inside", "goes_into", "on", "spacing", "length", "depth",
    "from_edge",
}  # fmt: skip


def _tidy_item(item: Any) -> Any:
    if not isinstance(item, dict):
        return item
    cut = "into" in item
    result = {}
    for key, value in item.items():
        if key in _MAY_BE_EMPTY and (cut or key != "depth") and value in (0, "", "none", "null"):
            continue
        result[key] = value
    if cut and isinstance(result.get("widths"), int | float):
        result["widths"] = [result["widths"]]
    return result
