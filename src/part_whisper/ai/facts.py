"""What the user asked for, before any shape is chosen.

The AI fills in `Understanding` in the first step. Numbers are taken over only when they stand in
the user's own text. See said.py.
"""

from __future__ import annotations

import re
from collections.abc import Sequence
from typing import Annotated, Any, Literal

from pydantic import (
    BaseModel,
    ConfigDict,
    Field,
    ValidationInfo,
    field_validator,
    model_validator,
)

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
MOST_TEXT = 2000
"""Characters of one text in an answer. Everything that follows is of no use."""


class Answer(BaseModel):
    """Part of an answer of an AI. Long texts are cut, because a small model can't count them."""

    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True, allow_inf_nan=False)

    @model_validator(mode="before")
    @classmethod
    def _short_texts(cls, data: Any) -> Any:
        if isinstance(data, dict):
            return {k: v[:MOST_TEXT] if isinstance(v, str) else v for k, v in data.items()}
        return data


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
    value: Annotated[float, Field(gt=0, le=1e7)]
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
    sizes: Annotated[list[SaidSize], Field(max_length=40)] = Field(default_factory=list)
    load: SaidLoad | None = None
    screws: Annotated[list[SaidScrews], Field(max_length=10)] = Field(default_factory=list)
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

    @field_validator("questions", "sizes", "screws", mode="before")
    @classmethod
    def _short_lists(cls, value: object, info: ValidationInfo) -> object:
        """A small model that repeats itself fills a list without end. The first ones count."""
        most = {"questions": 2, "sizes": 40, "screws": 10}[info.field_name or "questions"]
        return value[:most] if isinstance(value, list) else value


def checked_sizes(facts: Understanding, text: str) -> list[SaidSize]:
    """Only the sizes whose number really stands in the text."""
    kept: list[SaidSize] = []
    for size in facts.sizes:
        true = said.said_angle(size.value, text) if size.unit == "deg" else False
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


MOST_KG = 10_000.0
MOST_NEWTONS = 100_000.0


def newtons(load: SaidLoad) -> float:
    return load.value if load.unit == "N" else load.value * KG_PER[load.unit] * said.GRAVITY


def too_large(load: SaidLoad) -> bool:
    return newtons(load) > (MOST_NEWTONS if load.unit == "N" else MOST_KG * said.GRAVITY)


def _as_said(weight: said.Weight, load: SaidLoad | None, times: int = 1) -> SaidLoad:
    """The load with the number of the text. Direction and quote come from the AI."""
    unit: Any = weight.unit if weight.unit in {"kg", "g", "lb", "N"} else "kg"
    value = weight.value
    if weight.mass_kg is None:
        unit, value = "N", weight.newtons
    elif unit != weight.unit:
        value = weight.mass_kg
    quote, direction = (load.said, load.direction) if load else (weight.quote, "down")
    # A larger number is too large in every unit, and then the answer says so.
    value = min(value * times, 1e7)
    return SaidLoad(said=quote, value=value, unit=unit, direction=direction)


def settle_load(
    load: SaidLoad | None, texts: Sequence[str], *, sure: bool = False
) -> tuple[SaidLoad | None, list[str]]:
    """The load that the user's own words name, whatever the AI has read.

    `texts` are the words of the user, the newest first. The newest ones with a weight decide. When
    they can mean several loads, these come back as choices for a question. `sure` is True when the
    first text answers such a question.
    """
    if sure and said.own_weight(texts[0]) and not said.weights(texts[0]):
        return None, []  # the answer says that the weight is the one of the part itself
    text = next((text for text in texts if said.weights(text)), "")
    found = said.weights(text)
    if load and not found and any(said.own_weight(text) for text in texts):
        return None, []  # the only weight is the one of the part itself. The answer says so
    if load and not sure and len(found) == 1 and said.unclear_weight(text):
        return load, [f"{found[0]} in all", own_weight_choice(found[0])]
    if not found or (load is None and not sure and not said.carries(text)):
        return load, []
    if len(found) > 1:
        choices = [str(weight) for weight in found[:4]]
        unclear = [w for w in found if said.who_weighs(text, w.start) == "open"]
        if len(found) == 2 and len(unclear) == 1:
            (own,), (other,) = unclear, [w for w in found if w is not unclear[0]]
            both = f"{other}, and it may weigh at most {own} itself"
            return load, [both, f"{_sum(found)} in all"]
        small, large = sorted(found, key=lambda weight: weight.newtons)[:: len(found) - 1]
        limited = said.has_limit(text, small.start)
        if len(found) == 2 and limited and large.newtons >= 3 * small.newtons:
            # "For 15 kg, and it should stay under 120 g"
            both = f"{large}, and it may weigh at most {small} itself"
            return load, [both, *choices, f"{_sum(found)} in all"]
        # "1,200 kg" is one number that can be read in two ways, and not two loads.
        apart = len({weight.start for weight in found}) == len(found)
        return load, [*choices, f"{_sum(found)} in all"] if apart else choices
    weight = next(iter(found))
    each = said.for_each(weight, text) or 1
    times = round(newtons(load) / weight.newtons) if load else 1
    several = said.said_plain(times, text) or said.said_again(text)
    if 1 < times <= 100 and times != each and several:
        # "3 bags of 2 kg": only the user knows whether 2 kg or 6 kg hang there.
        both = (f"{weight.value * n:g} {weight.unit} in all" for n in (each, times))
        return load, list(both)
    return _as_said(weight, load, each), []


def own_weight_choice(weight: said.Weight) -> str:
    return f"It may weigh at most {weight} itself"


def _sum(found: Sequence[said.Weight]) -> str:
    """ "A 2 kg lamp and a 3 kg board" can also hang there together."""
    if len({weight.unit for weight in found}) == 1:
        return f"{sum(weight.value for weight in found):g} {found[0].unit}"
    if all(weight.mass_kg is not None for weight in found):
        return f"{round(sum(weight.mass_kg or 0 for weight in found), 2):g} kg"
    return f"{round(sum(weight.newtons for weight in found), 1):g} N"


def changed_load(
    load: SaidLoad, old: LoadRequirement, text: str
) -> tuple[LoadRequirement | None, list[str]]:
    """A difference such as "3 kg more": the old load plus or minus the number, when the AI has
    calculated the same. Otherwise choices for a question. Nothing at all for any other text."""
    found = said.weights(text)
    before = old.force_n if old.force_n else (old.mass_kg or 0) * said.GRAVITY
    wanted = newtons(load)
    if not found:
        factor = next((f for f, words in _FACTORS.items() if words.search(text)), None)
        if factor is None or not _close(wanted, before * factor):
            return None, []
        return _as_user(load, old, before * factor), []
    if len(found) != 1:
        return None, []
    weight = found[0]
    step = weight.newtons * (said.for_each(weight, text) or 1)
    signs = said.steps(weight, text)
    if not signs:
        # The AI has read a difference, and our words for it are not in the text.
        signs = [s for s in (1, -1) if _close(wanted, before + s * step)]
        if not signs or _close(wanted, step):
            return None, []
        return None, [f"{_in_words(wanted, old, weight)} in all", f"{weight} in all"]
    totals = [before + sign * step for sign in signs if before + sign * step > 0]
    for total in totals:
        if _close(wanted, total) and not _close(total, step):
            return _as_user(load, old, total), []
    names = [_in_words(total, old, weight) for total in totals]
    return None, list(dict.fromkeys(f"{name} in all" for name in [*names, str(weight)]))


_FACTORS = {
    2.0: re.compile(r"\b(?:twice|doubl\w*|doppelt\w*|verdoppel\w*)\b|כפול|פי שתיים|פי 2", re.I),
    0.5: re.compile(r"\b(?:half|halve\w*|halb\w*|hälfte)\b|חצי", re.I),
}


def _in_words(total: float, old: LoadRequirement, weight: said.Weight) -> str:
    if old.force_n or weight.mass_kg is None:
        return f"{round(total, 2):g} N"
    return f"{round(total / said.GRAVITY, 3):g} kg"


def _as_user(load: SaidLoad, old: LoadRequirement, total: float) -> LoadRequirement | None:
    """A load that follows from the user's words, although its number does not stand there."""
    force = old.force_n is not None or load.unit == "N"
    value = round(total, 2) if force else round(total / said.GRAVITY, 3)
    exact = SaidLoad(said="", value=value, unit="N" if force else "kg", direction=load.direction)
    new = load_requirement(exact, "")
    return new.model_copy(update={"source": "user"}) if new else None


def load_requirement(load: SaidLoad | None, text: str) -> LoadRequirement | None:
    """The load for the checks. It counts as said by the user only when the text has the same
    amount with a unit of weight or force. When the text names one other amount, that one counts.

    None for a load outside the limits.
    """
    if load is None:
        return None
    found = [(w, said.for_each(w, text) or 1) for w in said.weights(text)]
    wanted = newtons(load)
    same = [item for item in found if _close(item[0].newtons * item[1], wanted)]
    same = same or [(w, 1) for w, _ in found if _close(w.newtons, wanted)]
    item = same[0] if same else found[0] if len(found) == 1 else None
    quote = None
    if item:
        weight, times = item
        load = _as_said(weight, load, times)
        own = said.quote(text, [load.said])
        inside = said.weights(own) if own else ()
        quote = own if len(inside) == 1 and inside[0].same(weight) else weight.quote
    force = round(load.value, 4) if load.unit == "N" else None
    mass = None if load.unit == "N" else round(load.value * KG_PER[load.unit], 4)
    if too_large(load) or not (force or mass):
        return None
    return LoadRequirement(
        said=quote,
        mass_kg=mass,
        force_n=force,
        direction=DIRECTIONS[load.direction],
        source="user" if item else "assumed",
    )


def _close(one: float, two: float) -> bool:
    return abs(one - two) <= 0.03 * max(one, two)


FOR_ALL = "The load is meant for everything together, not for each single thing."


def load_notes(facts: Understanding, text: str) -> list[str]:
    """What the user should know about the load when several things can hang on the part."""
    found = said.weights(text)
    if facts.load is None or len(found) != 1:
        return []
    times = said.for_each(found[0], text)
    if times == 1:
        several = (said.count_things(text) or 1) > 1
        return [FOR_ALL] if several else []
    if times is None:
        return [FOR_ALL]
    total = found[0].value * times
    return [f"{times} times {found[0]} make {total:g} {found[0].unit} for the whole part."]


# --------------------------------------------------------------------------- material

_PLASTIC = r"plastics?|kunststoff|plastik|פלסטיק"
_METAL = r"metal|metall|מתכת"
_MATERIALS: dict[Material, str] = {
    "PLA": rf"pla|{_PLASTIC}",
    "PETG": rf"petg|{_PLASTIC}",
    "ABS": rf"abs|{_PLASTIC}",
    "AL6061": rf"al ?6061|6061|alu|alumini?um|אלומיניום|{_METAL}",
    "S235": rf"s ?235|steel|stahl|פלדה|ברזל|{_METAL}",
}
_ANY_MATERIAL = "|".join(_MATERIALS.values())
_FOR_A_THING = re.compile(
    r"(?:\b(?:for|fits?|around|over|on|onto|into|against|holds?|holding|carr(?:y|ies)|supports?"
    r"|für|auf|um|über|an (?=d[aeiu]|ein|mein)|am|hält|trägt)\s*"
    r"(?:(?!(?:in|of|from|out|aus|made|use|using|with|mit|but|and|und|aber)\b)[^\W_]+[ -]){0,5}"
    r"|(?<!\w)ל(?!שנות|החליף|הפוך)\w+\s+(?:\w+\s+)?)$",
    re.IGNORECASE,
)
_CHANGE_MATERIAL = re.compile(
    r"\b(?:other|another|different|change|new|anderes?|neues?) (?:the )?material"
    r"|חומר אחר|(?:לשנות|להחליף|תחליף|שנה) (?:את )?ה?חומר",
    re.IGNORECASE,
)


def names_material(text: str, material: Material) -> bool:
    """True when the user wants the part itself from this material. "For a metal rod" does not."""
    if _CHANGE_MATERIAL.search(text):
        return True
    pattern = rf"(?<![^\W_])[מבל]?-?(?:{_MATERIALS[material]})(?![^\W_])"
    return any(
        not _FOR_A_THING.search(text, max(0, match.start() - 60), match.start())
        for match in re.finditer(pattern, text, re.IGNORECASE)
    )


def mentions_material(text: str) -> bool:
    """A material stands in the text, for the part or for something else."""
    pattern = rf"(?<![^\W_])[מבל]?-?(?:{_ANY_MATERIAL})(?![^\W_])"
    return re.search(pattern, text, re.IGNORECASE) is not None


# --------------------------------------------------------------------------- supports

SUPPORTS = re.compile(
    r"(?<!\bit )(?<!that )(?<!which )(?<!\bhe )\bsupports\b"
    r"(?!\s+(?:\d|(?:my|the|an?|our|your|its?|this|these|up|at|about|one|two)\b))"
    r"|\bsupport (?:material|structures?)|\bstütz(?:en|struktur\w*|material)\b"
    r"|תמיכות|תמיכה",
    re.IGNORECASE,
)
_NO_SUPPORTS = re.compile(
    r"(?:without|no|not|n't|avoid|free of|ohne|keine?|nicht|בלי|ללא|אין)\s+(?:[^\W\d_]+\s+){0,2}$",
    re.IGNORECASE,
)
_SUPPORT_FREE = re.compile(
    r"\bsupport[- ]?(?:free|less)\b|\b(?:no|without(?: any)?) support\b(?! (?:from|for))"
    r"|\bstütz(?:en)?frei",
    re.IGNORECASE,
)


SUPPORT_WISH = re.compile(
    r"(?:\b(?:without|no|not|avoid|ohne|keine?)\s+(?:[^\W\d_]+\s+){0,2}?|(?<!\w)(?:בלי|ללא)\s+)?"
    rf"(?:{SUPPORTS.pattern}|{_SUPPORT_FREE.pattern})",
    re.IGNORECASE,
)


def _supports(text: str) -> list[bool]:
    """For each place that names supports, whether they are not wanted there."""
    return [
        bool(_NO_SUPPORTS.search(text, max(0, match.start() - 40), match.start()))
        for match in SUPPORTS.finditer(text)
    ]


def allows_supports(text: str) -> bool:
    """ "Supports are fine", but not "it supports 5 kg" or "without supports"."""
    return any(not unwanted for unwanted in _supports(text))


def asks_no_supports(text: str) -> bool:
    return any(_supports(text)) or bool(_SUPPORT_FREE.search(text))


# --------------------------------------------------------------------------- screws


def said_count(screws: SaidScrews, text: str) -> int | None:
    """The number of holes, when the text really names it. "Spacer for M4" names none."""
    groups = said.screw_groups(text)
    rows = said.rows_of_screws(text)
    if rows and (not groups or (len(groups) == 1 and groups[0].count in rows)):
        return rows[1]
    times = _times(text) if len(groups) < 2 else 1
    if times > 1:
        one = groups[0].count if groups else screws.count
        if said.said_plain(one, text):
            return one * times
        return one if one % times == 0 and said.said_plain(one // times, text) else None
    if groups:
        return _count_of(screws, groups, text)
    # The one of "a grip for one drawer" counts no screws.
    if screws.count > 1 and said.said_plain(screws.count, text):
        return screws.count
    return 4 if said.in_the_corners(text) else None


_PARTS_WITH_HOLES = re.compile(
    r"\b(two|three|four|zwei|drei|vier|[234]) (?:[\w-]+ ){0,2}?"
    r"(?:legs|arms|flanges|wings|sides|leaves|halves|tabs|ears|lugs|ends|feet|schenkel|arme|flügel"
    r"|seiten|laschen)\b",
    re.IGNORECASE,
)
_HOLES_EACH = re.compile(
    r"\b(?:holes?|screws?)\b[^.;,]{0,25}\b(?:in|on|per|for) (?:each|every)\b"
    r"|\beach (?:with|has|having)\b[^.;,]{0,25}\b(?:holes?|screws?)\b|\bholes? each\b"
    r"|\b(?:je|jeweils) \w+ (?:\w+ )?(?:löcher\w*|bohrung\w*|schrauben\w*)",
    re.IGNORECASE,
)
_SPELLED = {"two": 2, "zwei": 2, "three": 3, "drei": 3, "four": 4, "vier": 4}


def _times(text: str) -> int:
    """ "Two legs, each with two holes" wants four holes."""
    parts = _PARTS_WITH_HOLES.search(text)
    if not parts or not _HOLES_EACH.search(text):
        return 1
    word = parts[1].lower()
    return _SPELLED.get(word) or int(word)


def _count_of(screws: SaidScrews, groups: Sequence[said.ScrewGroup], text: str) -> int | None:
    """The count of the group with this size. When several groups can be meant, the count of the AI
    stays if the text supports it: one of the numbers, or all of them together."""
    size = float(screws.size[1:])
    if len(groups) == 1:
        (group,) = groups
        # "One screw at each corner", "two at the top and the same at the bottom"
        several = group.again and screws.count > group.count and screws.count % group.count == 0
        if not several and said.the_same_there(text):
            return 2 * group.count
        return screws.count if several else group.count
    sized = [g for g in groups if g.diameter is not None]
    same = [g.count for g in sized if abs((g.diameter or 0) - size) < 0.9]
    open_ones = [g.count for g in groups if g.diameter is None]
    if len(same) == 1 and (len(sized) > 1 or not open_ones):
        return same[0]
    if len(same) == 1 and groups[0].diameter is not None:
        first, more = same[0], sum(open_ones)
        if len(open_ones) > 1 and more == first:
            return first  # "4 M5 screws, two into the wall and two into the shelf"
        counted = screws.count == first + more
        if groups[1].joined or (groups[0].placed and (more > 1 or counted)):
            return first + more  # "two M4 screws at the top, two at the bottom"
        # "3 M4 screws on the back, one in the middle" are three. Otherwise both can be meant.
        return first + more if more > 1 and counted else first
    counts = [*same, *open_ones]
    return screws.count if screws.count in {*counts, sum(counts)} else None


def names_largest_size(size: Sequence[float], text: str) -> bool:
    """A limit in clear words: one number for each side, or a cube. A single number that happens to
    stand in the text is not enough."""
    if not _LIMIT.search(text):
        return False
    once = all(said.times_said(value, text) >= list(size).count(value) for value in size)
    return once or (len(set(size)) == 1 and bool(_ALL_SIDES.search(text)))


_LIMIT = re.compile(
    r"\bfits?\b|\bmax\w*|\bat most|\bno (?:larger|bigger|more|wider|longer)"
    r"|\bnot (?:larger|bigger|more)|\bwithin|\blargest|\bbiggest|\blimit|\bprinter|\bprint bed"
    r"|\bunder\b|\bup to\b|höchstens|passt|passen|drucker|druckbett|\bbis zu|nicht größer"
    r"|מקסימום|מקסימלי|לכל היותר|(?<!\w)עד(?!\w)|להיכנס|נכנס|מדפסת",
    re.IGNORECASE,
)
_ALL_SIDES = re.compile(
    r"\bcubes?\b|\bcubic|in (?:every|all|each|any) directions?"
    r"|(?:each|every|all|any) (?:sides?|way)"
    r"|würfel|in (?:jede|alle)\w* richtung\w*|jede seite|קובי|לכל כיוון|בכל כיוון",
    re.IGNORECASE,
)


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
