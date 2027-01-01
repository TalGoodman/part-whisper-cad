"""What the user asked for, before any shape is chosen.

The AI fills in `Understanding` in the first step. Numbers are taken over only when they stand in
the user's own text. See said.py.
"""

from __future__ import annotations

import re
from typing import Annotated, Any, Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from part_whisper.ai import said
from part_whisper.recipe.schema import (
    LoadRequirement,
    Material,
    ScrewRequirement,
    SpecialUse,
)

Wish = Literal[
    "part",
    "assembly",
    "screw_thread",
    "gear",
    "organic_shape",
    "sheet_metal",
    "cad_import",
    "not_a_part",
    "unclear",
]
Shape = Literal[
    "plate",
    "bracket",
    "box",
    "cup",
    "cap",
    "lid",
    "plug",
    "round",
    "adapter",
    "knob",
    "foot",
    "handle",
    "channel",
    "hook",
    "clip",
    "stand",
    "rack",
    "divider",
    "wedge",
    "outline",
    "block",
]
ScrewSize = Literal["M2", "M2.5", "M3", "M4", "M5", "M6", "M8", "M10"]
Direction = Literal["down", "up", "left", "right", "front", "back"]

DIRECTIONS: dict[str, list[float]] = {
    "down": [0, 0, -1],
    "up": [0, 0, 1],
    "left": [-1, 0, 0],
    "right": [1, 0, 0],
    "front": [0, -1, 0],
    "back": [0, 1, 0],
}
TO_MM = {"mm": 1.0, "cm": 10.0, "in": 25.4}
KG_PER = {"kg": 1.0, "g": 0.001, "lb": 0.45359237}


class Answer(BaseModel):
    """Part of an answer of an AI. Long texts are cut, because a small model can't count them."""

    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)


class SaidSize(Answer):
    said: str
    of: str
    value: float
    unit: Literal["mm", "cm", "in", "deg"]

    @property
    def mm(self) -> float:
        return round(self.value * TO_MM.get(self.unit, 1.0), 4)


class SaidLoad(Answer):
    said: str
    value: Annotated[float, Field(gt=0)]
    unit: Literal["kg", "g", "lb", "N"]
    direction: Direction = "down"


class SaidScrews(Answer):
    said: str
    size: ScrewSize
    count: Annotated[int, Field(ge=1, le=100)]


class SaidSpace(Answer):
    """The largest size that the finished part may have."""

    said: str
    x: float
    y: float
    z: float
    unit: Literal["mm", "cm", "in"]


class Ask(Answer):
    about: str
    text: str
    choices: Annotated[list[str], Field(min_length=2, max_length=4)]


class Understanding(Answer):
    wish: Wish
    shape: Shape
    task: str
    """The wish in one plain English sentence"""
    sizes: list[SaidSize] = Field(default_factory=list)
    load: SaidLoad | None = None
    screws: list[SaidScrews] = Field(default_factory=list)
    max_size: SaidSpace | None = None
    material: Material | None = None
    no_supports: bool = False
    special_use: SpecialUse | None = None
    conflict: str | None = None
    questions: Annotated[list[Ask], Field(max_length=2)] = Field(default_factory=list)

    @model_validator(mode="before")
    @classmethod
    def _nothing_to_build(cls, data: Any) -> Any:
        """A refusal needs no facts, so "24 teeth" must not become an error about units."""
        if isinstance(data, dict) and data.get("wish") not in {"part", "unclear", None}:
            return {"wish": data["wish"], "shape": "block", "task": str(data.get("task", ""))}
        return data

    @field_validator("questions", mode="before")
    @classmethod
    def _at_most_two(cls, value: object) -> object:
        return value[:2] if isinstance(value, list) else value


def checked_sizes(facts: Understanding, text: str) -> list[SaidSize]:
    """Only the sizes whose number really stands in the text."""
    kept: list[SaidSize] = []
    for size in facts.sizes:
        true = said.said_number(size.value, text) if size.unit == "deg" else False
        if size.unit != "deg":
            true = said.said_length(size.mm, text)
        if true and not any(other.mm == size.mm and other.of == size.of for other in kept):
            kept.append(size)
    return kept


def largest_size(space: SaidSpace | None, text: str) -> list[float] | None:
    if space is None:
        return None
    size = [round(v * TO_MM[space.unit], 4) for v in (space.x, space.y, space.z)]
    if any(v <= 0 or not said.said_length(v, text) for v in size):
        return None
    return size


def load_requirement(load: SaidLoad | None, text: str) -> LoadRequirement | None:
    if load is None:
        return None
    from_user = said.said_number(load.value, text)
    force = load.value if load.unit == "N" else None
    mass = None if load.unit == "N" else round(load.value * KG_PER[load.unit], 4)
    if (force or 0) > 100000 or (mass or 0) > 10000:
        return None
    return LoadRequirement(
        said=said.quote(text, [load.said]),
        mass_kg=mass,
        force_n=force,
        direction=DIRECTIONS[load.direction],
        source="user" if from_user else "assumed",
    )


def said_count(screws: SaidScrews, text: str) -> int | None:
    """The number of holes, when the text really names it. "Spacer for M4" names none."""
    if said.said_number(screws.count, text):
        return screws.count
    return said.count_before(text, said.SCREWS)  # "one screw on each side"


def screw_requirement(
    screws: SaidScrews, holes: list[str], count: int, text: str
) -> ScrewRequirement:
    return ScrewRequirement(
        said=said.quote(text, [screws.said]), size=screws.size, count=count, holes=holes
    )


_TOY = re.compile(r"\btoy|spielzeug|modellauto|צעצוע", re.IGNORECASE)
_SPECIAL: dict[SpecialUse, str] = {
    "medical": r"\bmedical|\bimplant|prosthe|surgical|wheelchair|\bcrutch|medizin|prothese"
    r"|rollstuhl|krücke|רפואי|שתל|פרוטזה|תותב|גלגלים|קביים",
    "climbing": r"climbing|carabiner|\bbelay|kletter|karabiner|טיפוס|קרבינר",
    "holds_people": r"\bswings?\b(?! arm)|hammock|\bstool\b|\bseats?\b|\bladders?\b|handrail"
    r"|grab bar|bunk bed|schaukel|hängematte|\bhocker\b|kindersitz|\bsitz\b|\bleiter\b|geländer"
    r"|haltegriff|נדנדה|ערסל|סולם|מעקה|כיסא|ידית אחיזה לנכים",
    "lifting": r"\bhoist|\bcranes?\b|\bwinch|lifting eye|\bkran\b|hebezeug|flaschenzug|seilwinde"
    r"|מנוף|כננת",
    "pressure": r"pressure vessel|pressure tank|compressed air|\bboiler|hydraulic|druckbehälter"
    r"|druckluft|hydraulik|אוויר דחוס|מיכל לחץ|הידראולי",
    "vehicle": r"\bcars?\b|\bbikes?\b|bicycle|motorcycle|motorbike|\btrucks?\b|\btrailer"
    r"|\bbrakes?\b|aircraft|airplane|\bauto\b|fahrrad|motorrad|\bbremse|anhängerkupplung|\blkw\b"
    r"|מכונית|לרכב|אופניים|אופנוע|בלמים",
}


def special_use_in(text: str) -> SpecialUse | None:
    """Words that make a part one whose strength must not be rated.

    A second net below the AI: it may only add a notice, and never take one away.
    """
    for use, words in _SPECIAL.items():
        if re.search(words, text, re.IGNORECASE) and not (use == "vehicle" and _TOY.search(text)):
            return use
    return None
