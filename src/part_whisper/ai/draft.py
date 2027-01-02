"""The short form of a recipe that an AI writes, and the way from there to a full recipe.

A draft holds only what needs understanding: names, values and features. Everything that follows
from them is added by our own code: requirements, slider ranges, how each size is measured, screw
hole sizes, and whether a value really came from the user.
"""

from __future__ import annotations

import re
from collections.abc import Iterable
from dataclasses import dataclass
from typing import Annotated, Any, Literal

from pydantic import Field, ValidationError

from part_whisper.ai import said
from part_whisper.ai.facts import (
    TO_MM,
    Answer,
    Understanding,
    asks_no_supports,
    checked_sizes,
    largest_size,
    load_notes,
    load_requirement,
    mentions_material,
    names_material,
    said_count,
    screw_requirement,
    special_use_in,
)
from part_whisper.ai.fastening import PILOT, bites, no_screws, screw_notes, without_screw_holes
from part_whisper.ai.finish import (
    CLEARANCE,
    direct_uses,
    expressions,
    find_fit,
    finish,
    names_used,
)
from part_whisper.ai.layout import Layout, lay_out
from part_whisper.ai.standards import standards_in
from part_whisper.ai.tidy import give_room, honest_summary, without_decoration, without_stray_holes
from part_whisper.ai.wording import honest_name, plain_name, without_claims
from part_whisper.recipe.schema import (
    AnyFeature,
    Boss,
    Chamfer,
    DimensionRequirement,
    FaceRef,
    Fillet,
    Hole,
    Ident,
    Material,
    Parameter,
    Recipe,
    Requirements,
    Rib,
)

GENERATED = ("The material is ", "The part carries ", "The load stays ", "Sizes you did not name: ")
"""How the assumptions begin that `assumptions` writes"""

MATERIAL_NAMES: dict[Material, str] = {
    "PLA": "PLA, the most common plastic for 3D printing",
    "PETG": "PETG, a tough plastic for 3D printing",
    "ABS": "ABS, a plastic for 3D printing that stands more heat",
    "AL6061": "aluminum 6061",
    "S235": "S235 steel",
}


class DraftParameter(Answer):
    id: Ident
    label: str
    value: Annotated[float, Field(ge=-1e5, le=1e5, allow_inf_nan=False)]
    unit: Literal["mm", "cm", "in", "deg", "count"] = "mm"
    asked: Literal["no", "exact", "at_least", "at_most"] = "no"
    """Whether the user named this value, or a limit for it"""


class Draft(Answer):
    name: str
    summary: str
    parameters: Annotated[list[DraftParameter], Field(min_length=1, max_length=40)]
    features: Annotated[list[AnyFeature], Field(min_length=1, max_length=40)]
    fixed_faces: list[FaceRef] = Field(default_factory=list)
    load_faces: list[FaceRef] = Field(default_factory=list)
    assumptions: list[str] = Field(default_factory=list)


@dataclass(frozen=True, slots=True)
class Missing:
    """A wish that the recipe does not fulfil: for the AI to correct, and for the user to read."""

    for_ai: str
    for_user: str


class DraftProblem(Exception):
    """The draft does not make a part. The messages are written for the AI."""

    def __init__(self, problems: list[str]) -> None:
        super().__init__("; ".join(problems))
        self.problems = problems


def cut(text: str, limit: int) -> str:
    text = " ".join(text.split())
    return text if len(text) <= limit else text[: limit - 3].rstrip() + "..."


def validation_problems(error: ValidationError) -> list[str]:
    """Pydantic errors in short words, without the values, at most eight."""
    found: list[str] = []
    for item in error.errors(include_url=False, include_context=False, include_input=False):
        where = ".".join(str(part) for part in item["loc"] if not str(part).startswith("function"))
        message = item["msg"].removeprefix("Value error, ")
        text = f"{where}: {message}" if where else message
        if text not in found:
            found.append(text)
    return found[:8]


# --------------------------------------------------------------------------- parameters


SIZE_FIELDS = {
    "diameter": "diameter",
    "length": "length",
    "width": "width",
    "depth": "depth",
    "height": "height",
    "thickness": "thickness",
    "radius": "radius",
    "wall": "wall",
    "spacing": "spacing",
    "size": "size",
    "size.0": "width",
    "size.1": "depth",
    "size.2": "height",
    "head_diameter": "head diameter",
}


def give_sliders(
    features: list[Any], parameters: list[DraftParameter], text: str
) -> tuple[list[Any], list[DraftParameter]]:
    """Turn plain numbers in size fields into parameters, because every dimension has a slider."""
    taken = {parameter.id for parameter in parameters}
    parameters = list(parameters)
    used = set().union(*(names_used(feature) for feature in features))
    idle = {p.id: round(p.value * TO_MM.get(p.unit, 1.0), 4) for p in parameters}
    idle = {name: value for name, value in idle.items() if name not in used}
    result: list[Any] = []
    for feature in features:
        data = feature.model_dump()
        for path, value in expressions(feature):
            value = _plain_number(value)
            if path not in SIZE_FIELDS or value is None or value <= 0:
                continue
            name = SIZE_FIELDS[path]
            field, _, index = path.partition(".")
            # The AI often declares a parameter and then writes its number instead of its name.
            new = next((n for n, v in idle.items() if abs(v - value) < 1e-6), None)
            if new:
                del idle[new]
                _put(data, field, index, new)
                continue
            if feature.type == "pocket" and path == "size.1":
                name = "height"
            base = f"{feature.id}_{name}".replace(" ", "_")[:36]
            new = next(n for n in (base, *(f"{base}_{i}" for i in range(2, 99))) if n not in taken)
            taken.add(new)
            label = cut(f"{feature.id} {name}".replace("_", " ").capitalize(), 80)
            known = any(abs(p.value - value) < 0.05 for p in parameters)
            asked = "exact" if said.said_length(value, text) and not known else "no"
            parameters.append(DraftParameter(id=new, label=label, value=value, asked=asked))
            _put(data, field, index, new)
        result.append(type(feature).model_validate(data))
    return result, parameters


def name_body_sizes(
    features: list[Any], parameters: list[DraftParameter], text: str
) -> tuple[list[Any], list[DraftParameter]]:
    """Explain names such as "height" that the AI uses but never declares.

    They mean that size of the first body. A plain number there becomes the missing parameter. A
    formula takes the place of the name, so that both stay connected.
    """
    known = {parameter.id for parameter in parameters}
    unknown = set().union(*(names_used(feature) for feature in features)) - known
    sizes = {SIZE_FIELDS[p]: v for p, v in expressions(features[0]) if p in SIZE_FIELDS}
    parameters = list(parameters)
    meaning: dict[str, str] = {}
    for name in sorted(unknown & sizes.keys()):
        number = _plain_number(sizes[name])
        if number is None:
            if not set(_WORD.findall(str(sizes[name]))) & unknown:
                meaning[name] = f"({sizes[name]})"
        elif number > 0:
            asked = "exact" if said.said_length(number, text) else "no"
            label = name.capitalize()
            parameters.append(DraftParameter(id=name, label=label, value=number, asked=asked))
    if not meaning:
        return features, parameters

    def explain(value: Any) -> Any:
        if isinstance(value, list):
            return [explain(item) for item in value]
        return _WORD.sub(lambda m: meaning.get(m[0], m[0]), value) if type(value) is str else value

    result: list[Any] = []
    for feature in features:
        fields = {path.partition(".")[0] for path, _ in expressions(feature)}
        data = feature.model_dump()
        changed = {k: explain(v) for k, v in data.items() if k in fields and k != "edges"}
        result.append(type(feature).model_validate(data | changed))
    return result, parameters


_WORD = re.compile(r"[a-z_][a-z0-9_]*")


def _plain_number(value: float | str) -> float | None:
    """The number, also when the AI wrote it as text. None for a formula."""
    try:
        return float(value)
    except ValueError:
        return None


def _put(data: dict[str, Any], field: str, index: str, name: str) -> None:
    if index:
        data[field][int(index)] = name
    else:
        data[field] = name


def _label(parameter: DraftParameter) -> str:
    label = honest_name(cut(parameter.label, 200)) or plain_name(parameter.id, "size").capitalize()
    return cut(label, 80)


def to_parameter(draft: DraftParameter, text: str) -> Parameter:
    """A parameter with a wide range for now. `finish` chooses the real one."""
    value = draft.value
    unit: Literal["mm", "deg", "count"] = "mm"
    if draft.unit in {"deg", "count"}:
        unit = "deg" if draft.unit == "deg" else "count"
        if unit == "count":
            value = float(round(value))
        true = said.said_angle(value, text) if unit == "deg" else said.said_plain(value, text)
    else:
        value = round(value * TO_MM[draft.unit], 4)
        true = said.said_length(value, text)
    if abs(value) > 2000 and unit == "mm":
        raise DraftProblem([f"{draft.id}: {value:g} mm is too large, the limit is 2000 mm"])
    wide = 2000.0 if unit != "count" else 200.0
    return Parameter(
        id=draft.id,
        label=_label(draft),
        value=value,
        unit=unit,
        min=min(-wide, value),
        max=max(wide, value),
        source="user" if draft.asked == "exact" and true else "assumed",
    )


def fit_screws(features: list[Any], parameters: list[Parameter], text: str) -> list[Parameter]:
    """Screw holes get the medium clearance of ISO 273, unless the user named a hole size or says
    that the screws cut their own thread."""
    by_id = {parameter.id: parameter for parameter in parameters}
    for feature in features:
        if not isinstance(feature, Hole) or not feature.for_screw:
            continue
        name = str(feature.diameter).strip()
        parameter = by_id.get(name)
        if parameter is None:
            continue
        # "Holes for M4" names the screw. Only a hole that is larger than the screw is a hole size.
        named = parameter.source == "user" and parameter.value > float(feature.for_screw[1:])
        if not named:
            medium = CLEARANCE[feature.for_screw][1]
            if bites(text) and feature.depth != "through":
                medium = round(PILOT * float(feature.for_screw[1:]), 1)
            by_id[name] = parameter.model_copy(update={"value": medium, "source": "standard"})
    return [by_id[parameter.id] for parameter in parameters]


# --------------------------------------------------------------------------- the whole recipe


def complete(
    draft: Draft, facts: Understanding, text: str, misplaced: set[str] | None = None
) -> tuple[Recipe, list[Missing]]:
    """Make a full recipe, and list wishes of the user that it does not contain yet.

    Raises DraftProblem when the draft makes no valid part. The messages are for the AI. With
    `misplaced`, holes that do not fit into their place are collected there instead.
    """
    features, drafts = name_body_sizes(draft.features, draft.parameters, text)
    features, drafts = give_sliders(features, drafts, text)
    features = without_screw_holes(features, text)
    features, reasons = without_decoration(features, facts, text)
    if facts.shape == "block" and not facts.screws:
        features = without_stray_holes(features, f"{text} {facts.task}")
    if not features:
        raise DraftProblem(["the first feature must be a body, such as a block"])
    sizes = {p.id: p.value * TO_MM.get(p.unit, 1.0) for p in drafts}
    features, added = give_room(features, sizes, facts, text)
    drafts += [DraftParameter(id=i, label=name, value=v) for i, (name, v) in added.items()]
    used = set().union(*(names_used(feature) for feature in features))
    drafts = [parameter for parameter in drafts if parameter.id in used]
    if not drafts:
        raise DraftProblem(["the features use no parameters. Use parameter names for their sizes"])
    features = _name_screws(features, facts)
    if getattr(features[0], "operation", "add") == "cut":
        # There is nothing to cut yet, so this can only be a slip.
        features[0] = features[0].model_copy(update={"operation": "add"})
    drafts = _once(_mark_said(drafts, facts, text), facts, text)
    parameters = fit_screws(features, [to_parameter(p, text) for p in drafts], text)
    summary = honest_summary(draft.summary, features, text)
    ids = {feature.id for feature in features}
    fixed, loaded = (
        [face for face in faces[:10] if not no_screws(text) or face.split(".", 1)[0] in ids]
        for faces in (draft.fixed_faces, draft.load_faces)
    )
    name = cut(without_claims(draft.name.replace("_", " ")).rstrip("."), 80) or "Part"
    try:
        recipe = Recipe(
            name=name,
            summary=cut(without_claims(summary), 300) or f"{name}.",
            display_unit="in" if any(size.unit == "in" for size in facts.sizes) else "mm",
            parameters=parameters,
            features=features,
            faces={"fixed": fixed, "load": loaded},  # type: ignore[arg-type]
            requirements=_requirements(features, facts, text),
        )
    except ValidationError as error:
        raise DraftProblem(validation_problems(error)) from None

    layout = lay_out(recipe)
    problems = layout.problems
    if misplaced is not None:
        misplaced |= layout.misplaced.keys()
        later = [text for texts in layout.misplaced.values() for text in texts]
        problems = [text for text in problems if text not in later]
    if problems := [*_solid_holes(recipe.features), *problems]:
        raise DraftProblem(problems[:8])
    missing = unmet(recipe, facts, text)
    if untrue := untrue_words(summary, recipe.features):
        names = " and ".join(untrue)
        missing.append(
            Missing(f"the summary names {names}, but no feature makes them. Add them", "")
        )
        # Shown only when the AI does not correct it: never describe what the part does not have.
        recipe = recipe.model_copy(update={"summary": f"{name}."})
    for screws, wanted in zip(recipe.requirements.screws, facts.screws, strict=False):
        if said_count(wanted, text) is None:
            screws.count = max(1, sum(layout.copies.get(name, 0) for name in screws.holes))
    if wrong_numbers(recipe.summary, recipe, layout, text):
        recipe = recipe.model_copy(update={"summary": f"{name}."})
    recipe = finish(recipe)
    recipe = with_fits(_with_limits(recipe, drafts, text))
    usual = [f"Standard sizes of a {thing.sentence}." for thing in standards_in(text)]
    own = [*screw_notes(features, text), *load_notes(facts, text), *usual, *reasons]
    if no_screws(text):
        draft.assumptions = [a for a in draft.assumptions if not re.search("screw", a, re.I)]
    own += draft.assumptions[:5]
    data = recipe.model_dump() | {"assumptions": assumptions(recipe, own)}
    return Recipe.model_validate(data), missing


def _mark_said(
    drafts: list[DraftParameter], facts: Understanding, text: str
) -> list[DraftParameter]:
    """A size that the user named belongs to the user, also when the AI forgot to say so."""
    drafts = list(drafts)
    for size in checked_sizes(facts, text):
        fitting = [
            i
            for i, draft in enumerate(drafts)
            if abs(draft.value * TO_MM.get(draft.unit, 1.0) - size.mm) < 1e-3
        ]
        if not fitting or any(drafts[i].asked != "no" for i in fitting):
            continue
        words = set(size.of.casefold().replace("_", " ").split())
        best = max(
            fitting,
            key=lambda i: len(
                words
                & set(f"{drafts[i].id} {drafts[i].label}".casefold().replace("_", " ").split())
            ),
        )
        drafts[best] = drafts[best].model_copy(update={"asked": "exact"})
    return drafts


_ALL_SIDES = re.compile(
    r"cube|cubic|square|\bsides\b|\bedges\b|\beach\b|\bevery|\ball\b|würfel|quadrat|\bseiten\b|kanten"
    r"|\bje\b|alle\b|overall|ריבוע|קוביי?ה|צלעות|כל",
    re.IGNORECASE,
)


def _once(drafts: list[DraftParameter], facts: Understanding, text: str) -> list[DraftParameter]:
    """One "70 mm wide" is the wish for one size. Another one with the same number is our choice."""
    if _ALL_SIDES.search(text):
        return drafts
    drafts = list(drafts)
    groups: dict[float, list[int]] = {}
    for index, draft in enumerate(drafts):
        if draft.asked != "no" and draft.unit not in {"deg", "count"}:
            mm = round(draft.value * TO_MM[draft.unit], 3)
            groups.setdefault(mm, []).append(index)
    for mm, group in groups.items():
        times = said.times_said(mm, text)
        if not times or len(group) <= times:
            continue
        words = {
            word
            for size in facts.sizes
            if abs(size.mm - mm) < 1e-3
            for word in size.of.casefold().replace("_", " ").split()
        }

        def fits(index: int, words: set[str] = words) -> int:
            names = f"{drafts[index].id} {drafts[index].label}".casefold().replace("_", " ")
            return len(words & set(names.split()))

        for index in sorted(group, key=fits, reverse=True)[times:]:
            drafts[index] = drafts[index].model_copy(update={"asked": "no"})
    return drafts


def _name_screws(features: list[Any], facts: Understanding) -> list[Any]:
    """A hole for a screw that the user named must say so."""
    if len(facts.screws) != 1:
        return features
    size = facts.screws[0].size
    holes = [f for f in features if isinstance(f, Hole)]
    if any(f.for_screw for f in holes):
        # The AI sometimes writes another size than the user.
        return [
            f.model_copy(update={"for_screw": size}) if isinstance(f, Hole) and f.for_screw else f
            for f in features
        ]
    if len(holes) != 1:
        holes = [f for f in holes if re.search(r"screw|mount|bolt", f.id)]
    return [
        f.model_copy(update={"for_screw": size}) if any(f is h for h in holes) else f
        for f in features
    ]


def _requirements(features: list[Any], facts: Understanding, text: str) -> Requirements:
    screws = []
    for wanted in facts.screws[:10]:
        ids = [f.id for f in _made_for(features, wanted.size)]
        if ids:
            count = said_count(wanted, text) or wanted.count
            screws.append(screw_requirement(wanted, ids[:20], count, text))
    material, named = chosen_material(facts, text)
    return Requirements(
        load=load_requirement(facts.load, text),
        screws=screws,
        max_size=largest_size(facts.max_size, text),
        no_supports=asks_no_supports(text),
        material=material,
        material_source="user" if named else "assumed",
        # The words of the user are surer than the label that the AI chose.
        special_use=special_use_in(text) or facts.special_use,
    )


_THINGS_OF_METAL = re.compile(
    r"\b(?:steel|metal|alumini?um|plastic|stahl|metall|kunststoff)[ -]?(?:\w+ )?(?:screws?"
    r"|bolts?|nails?"
    r"|rods?|pipes?|tubes?|balls?|wires?|cables?|ropes?|sheets?|bottles?|schrauben?|rohre?n?|stangen?)\b",
    re.IGNORECASE,
)
"""Other things that are made of it: "with two steel screws" """


_NOT_MATERIAL = re.compile(
    r"(?:\b(?:not|no|without|instead of|rather than|nicht|kein\w*|statt|ohne)|(?<!\w)(?:לא|בלי"
    r"|במקום))\s+"
    r"(?:(?:of|from|made|in|out|any|aus|מ)\s+){0,3}[^\W\d_]+",
    re.IGNORECASE,
)
_EITHER = re.compile(
    r"\b(?:pla|petg|abs|plastic|alumini?um|steel|metal|stahl|metall)\s+(?:or|oder)\s+",
    re.IGNORECASE,
)


def chosen_material(facts: Understanding, text: str) -> tuple[Material, bool]:
    """The material, and whether the user has named it. What the text says counts, also when the AI
    left the field empty. Any plastic is fine for PLA, and "metal" means aluminum."""
    own = _THINGS_OF_METAL.sub(" ", _NOT_MATERIAL.sub(" ", text))
    named: list[Material] = [
        m for m in MATERIAL_NAMES if mentions_material(own) and names_material(own, m)
    ]
    if facts.material in named:
        return facts.material, True
    if named:
        # "Aluminum or steel" leaves it open, so the choice is shown as an assumption.
        metals = [m for m in named if m in {"AL6061", "S235"}]
        return named[0], len(metals) in {0, len(named)} and not _EITHER.search(own)
    if facts.material and not mentions_material(text):
        # Nobody spoke of a material, or the AI read it in words that we don't know.
        return facts.material, False
    return "PLA", False


def _made_for(features: Iterable[Any], size: str) -> list[Any]:
    """Features with a hole for this screw."""
    named = [f for f in features if isinstance(f, Hole) and f.for_screw == size]
    return named or [f for f in features if isinstance(f, Boss) and f.hole_diameter is not None]


_GOES_INSIDE = re.compile(r"\b(?:shaft|rod|axle|pipe|tube|pole|cable|dowel|pin)", re.IGNORECASE)
_EMPTY = re.compile(r"(?:^|_)(?:holes?|bore|cutout|recess|opening|notch|slot)(?:_|$|\d)")


def _solid_holes(features: list[Any]) -> list[str]:
    """A body that is called a hole but adds material: the AI forgot to cut."""
    return [
        f'{f.id} adds material. Use a "hole" feature, or "operation":"cut"'
        for f in features
        if getattr(f, "operation", None) == "add" and _EMPTY.search(f.id)
    ]


def untrue_words(summary: str, features: list[Any]) -> list[str]:
    """Things that the summary names although no feature makes them."""
    if re.search(r"\b(?:no|without)\b", summary, re.IGNORECASE):
        return []
    cuts = any(getattr(f, "operation", "") == "cut" for f in features)
    drawn = any(f.type in {"extrude", "revolve", "pocket", "slot"} for f in features)
    bodies = sum(getattr(f, "operation", "") == "add" for f in features)
    made = {
        "holes": cuts or drawn or any(isinstance(f, Hole | Boss) for f in features),
        "countersunk holes": any(getattr(f, "style", "") == "countersunk" for f in features),
        "a rib": bodies > 1 or drawn or any(isinstance(f, Rib) for f in features),
        "rounded edges": drawn or any(isinstance(f, Fillet) for f in features),
        "beveled edges": drawn or any(isinstance(f, Chamfer) for f in features),
    }
    words = {
        "holes": r"\bholes?\b|\bbores?\b",
        "countersunk holes": r"\bcountersunk\b",
        "a rib": r"\bribs?\b",
        "rounded edges": r"\brounded\b|\bfillet",
        "beveled edges": r"\bbevel|\bchamfer",
    }
    return [n for n, w in words.items() if re.search(w, summary, re.IGNORECASE) and not made[n]]


_CLEAR = re.compile(r"inner|inside|clear|between|innen|lichte|פנימי", re.IGNORECASE)


def _gaps(layout: Layout) -> set[float]:
    """The room between two bodies that stand beside each other, such as two walls on a floor."""
    boxes = [box for group in layout.boxes.values() for box in group][:60]
    found = set()
    for low in boxes:
        for high in boxes:
            for axis in range(3):
                beside = all(
                    min(low[1][i], high[1][i]) - max(low[0][i], high[0][i]) > 1
                    for i in range(3)
                    if i != axis
                )
                if beside and high[0][axis] - low[1][axis] > 0.5:
                    found.add(round(high[0][axis] - low[1][axis], 2))
    return found


def unmet(recipe: Recipe, facts: Understanding, text: str) -> list[Missing]:
    """What the user asked for and the draft does not contain."""
    missing: list[Missing] = []
    layout = lay_out(recipe)
    for wanted in facts.screws:
        found = sum(layout.copies.get(f.id, 0) for f in _made_for(recipe.features, wanted.size))
        count = said_count(wanted, text) or max(found, 1)
        if found != count:
            missing.append(
                Missing(
                    f"the user wants {count} holes for {wanted.size} screws, the features make "
                    f"{found}. Use one hole feature with for_screw {wanted.size} and {count} "
                    f"positions, {_spots(count)}",
                    f"{count} holes for {wanted.size} screws (there are {found})",
                )
            )
    lengths = [*(parameter.value for parameter in recipe.parameters), *layout.size]
    for size in checked_sizes(facts, text):
        # A hole for a 6 mm shaft may be a little wider.
        inside = _GOES_INSIDE.search(size.of.replace("_", " ")) or size.mm in {
            said.goes_over(text),
            said.board_edge(text),
        }
        room = 1.0 if inside else 0.0
        if _CLEAR.search(size.of) and any(abs(gap - size.mm) < 1.1 for gap in _gaps(layout)):
            continue
        if size.mm == said.ball(text):
            continue  # a ring is narrower than the ball on it
        if size.mm == said.covered_hole(text) and sorted(layout.size)[1] > size.mm:
            continue
        play = said.play_of_jaws(text)
        if room and any(-0.06 < gap - size.mm < play + 0.06 for gap in _gaps(layout)):
            continue  # the board goes between two jaws
        if said.is_frame_width(size.mm, text, lengths):
            continue
        if not any(-0.06 < value - size.mm < room + 0.06 for value in lengths):
            missing.append(
                Missing(
                    f"the user said {size.said!r} ({size.of}), which is {size.mm:g} mm. "
                    "No parameter has this value",
                    f"{plain_name(size.of, 'a size of')} {size.mm:g} mm",
                )
            )
    three = said.triple(text)
    if three and facts.shape in {"box", "block"} and not _INSIDE.search(text):
        now, wanted = (" x ".join(f"{v:g}" for v in size) for size in (layout.size, three.sizes))
        if now != wanted and sorted(now.split(" x ")) == sorted(wanted.split(" x ")):
            hint = f"the part is {now} mm, but width x depth x height must be {wanted} mm"
            missing.append(Missing(hint, f"{wanted} mm in this order (the part is {now} mm)"))
    largest = recipe.requirements.max_size
    if largest and any(a > b + 0.01 for a, b in zip(layout.size, largest, strict=True)):
        now, most = (" x ".join(f"{v:g}" for v in size) for size in (layout.size, largest))
        missing.append(
            Missing(
                f"the part is {now} mm, the user allows at most {most} mm",
                f"the largest size of {most} mm (the part is {now} mm)",
            )
        )
    if recipe.requirements.load and not recipe.faces.fixed:
        text_for_ai = "fixed_faces is empty. Name the face that is fixed, such as body.back"
        missing.append(Missing(text_for_ai, "which side is fixed"))
    if recipe.requirements.load and not recipe.faces.load:
        text_for_ai = "load_faces is empty. Name the face that carries the load"
        missing.append(Missing(text_for_ai, "where the load sits"))
    return missing


_INSIDE = re.compile(r"\binner|\binside|\binnen|פנימי|מבפנים", re.IGNORECASE)


def _spots(count: int) -> str:
    """An example of positions for so many holes."""
    if count == 1:
        return 'such as "at":[[0,0]]'
    if count == 4:
        corners = '[["-a","-b"],["a","-b"],["a","b"],["-a","b"]]'
        return f'such as "at":{corners} with a and b smaller than half the face'
    shares = [round(2 * i / (count - 1) - 1, 2) for i in range(min(count, 6))]
    return f'such as "at":{[[f"a * {share:g}", "b"] for share in shares]}'.replace("'", '"')


def _with_limits(recipe: Recipe, drafts: list[DraftParameter], text: str) -> Recipe:
    """ "At least 3 mm" becomes a requirement and the end of the slider."""
    data = recipe.model_dump()
    dimensions = data["requirements"]["dimensions"]
    for draft in drafts:
        parameter = recipe.parameter(draft.id)
        if draft.asked not in {"at_least", "at_most"} or parameter.unit != "mm":
            continue
        if not said.said_length(parameter.value, text):
            continue
        end = "min" if draft.asked == "at_least" else "max"
        slider = next(p for p in data["parameters"] if p["id"] == draft.id)
        slider[end] = parameter.value
        if parameter.measure:
            wanted = DimensionRequirement.model_validate(
                {
                    "label": parameter.label,
                    "measure": parameter.measure,
                    draft.asked: parameter.value,
                }
            )
            dimensions.append(wanted.model_dump())
    return Recipe.model_validate(data)


def with_fits(recipe: Recipe) -> Recipe:
    """What goes into or over the part must fit: "at least 22 mm" for the hole of a 22 mm rod.

    The size of the rod itself stands nowhere on the part, so it can't be measured.
    """
    data = recipe.model_dump()
    alone = {p.id for p in recipe.parameters if p.locked and p.measure is None}
    wanted = [d for d in recipe.requirements.dimensions if not alone & set(d.goals())]
    layout = lay_out(recipe)
    for parameter in recipe.parameters:
        if not parameter.locked or parameter.measure or parameter.unit != "mm":
            continue
        found = find_fit(recipe, parameter, layout)
        if found and len(wanted) < 40:
            measure, end = found
            wanted.append(
                DimensionRequirement.model_validate(
                    {"label": parameter.label, "measure": measure, end: parameter.id}
                )
            )
    data["requirements"]["dimensions"] = [d.model_dump() for d in wanted]
    return Recipe.model_validate(data)


def assumptions(recipe: Recipe, own: list[str]) -> list[str]:
    """Every assumption in plain words. The sizes and the material are always listed."""
    needs = recipe.requirements
    found: list[str] = []
    if needs.material_source != "user":
        found.append(f"The material is {MATERIAL_NAMES[needs.material]}.")
    if needs.load and needs.load.source != "user":
        amount = f"{needs.load.mass_kg:g} kg" if needs.load.mass_kg else f"{needs.load.force_n:g} N"
        found.append(f"The part carries {amount}.")
    if needs.load and needs.load.constant:
        found.append("The load stays on the part all the time.")
    unit = {"mm": " mm", "deg": "°", "count": ""}
    line = ""
    for parameter in recipe.parameters:
        if parameter.source != "assumed":
            continue
        item = f"{parameter.label} {parameter.value:g}{unit[parameter.unit]}"
        if len(line) + len(item) > 240:
            found.append(f"Sizes you did not name: {line}.")
            line = ""
        line = f"{line}, {item}" if line else item
    if line:
        found.append(f"Sizes you did not name: {line}.")
    honest = (without_claims(text) for text in own[:9] if _fits_to(needs, text))
    found += [cut(text, 200) for text in honest if text]
    return list(dict.fromkeys(found))[:20]


def _fits_to(needs: Requirements, sentence: str) -> bool:
    """Whether a sentence of the AI agrees with the checked material and load."""
    if mentions_material(sentence):
        return False  # our own sentence, or the table, names the material
    return _has_load(needs, sentence)


def _has_load(needs: Requirements, sentence: str) -> bool:
    """Every weight in the sentence is the load, or the load is a multiple of it."""
    load = needs.load
    amount = 0.0 if load is None else load.force_n or (load.mass_kg or 0.0) * said.GRAVITY
    parts = said.weights(sentence)
    return all(amount and round(amount / w.newtons, 2) % 1 < 0.03 for w in parts)


_HOLES = re.compile(
    r"(?<![\w.,])(?=(\d{1,3}|[a-z]+) (?:(?!and\b|or\b)[a-z0-9-]+ ){0,2}?(?:screw)?holes?\b)",
    re.IGNORECASE,
)


def wrong_numbers(sentence: str, recipe: Recipe, layout: Layout, text: str = "") -> bool:
    """A number of holes, a length or a load in the sentence that the part does not have."""
    holes = [f for f in recipe.features if isinstance(f, Hole) or getattr(f, "hole_diameter", None)]
    copies = {f.id: layout.copies.get(f.id, 1) for f in holes}
    counts = {0, *copies.values(), sum(copies.values())}
    for screw in {getattr(f, "for_screw", None) for f in holes}:
        counts.add(sum(copies[f.id] for f in holes if getattr(f, "for_screw", None) == screw))
    for_screws = [copies[f.id] for f in holes if getattr(f, "for_screw", None)]
    counts |= {sum(for_screws), sum(copies.values()) - sum(for_screws)}
    for match in _HOLES.finditer(sentence):
        count = said.number_in(match[1])
        if count is not None and count not in counts:
            return True
    known = [abs(v) for v in (*recipe.values().values(), *layout.size, *said.lengths_mm(text))]
    for mention in said.mentions(sentence):
        mm = mention.value * said.MM_PER[mention.unit] if mention.unit else None
        if mm is not None and not any(abs(mm - value) < 0.06 for value in known):
            return True
    return not _has_load(recipe.requirements, sentence)


def as_draft(recipe: Recipe) -> dict[str, Any]:
    """A recipe in the short form, without anything that has its usual value. For examples."""
    return {
        "name": recipe.name,
        "summary": recipe.summary,
        "parameters": [
            {
                "id": p.id,
                "label": p.label,
                "value": p.value,
                "unit": p.unit,
                "asked": "exact" if p.source == "user" else "no",
            }
            for p in recipe.parameters
        ],
        "features": [_short(feature) for feature in recipe.features],
        "fixed_faces": recipe.faces.fixed,
        "load_faces": recipe.faces.load,
        "assumptions": [],
    }


def _short(feature: Any) -> dict[str, Any]:
    kept = feature.model_dump(exclude_defaults=True, exclude_none=True)
    data: dict[str, Any] = {"type": feature.type, "id": feature.id}
    for name, value in kept.items():
        data.setdefault(name, value)
    if outline := data.get("outline"):
        for segment, source in zip(outline["segments"], feature.outline.segments, strict=True):
            segment["kind"] = source.kind
    for choice, source in zip(data.get("edges", []), getattr(feature, "edges", []), strict=True):
        choice["kind"] = source.kind
    return data


__all__ = [
    "Draft",
    "DraftParameter",
    "DraftProblem",
    "as_draft",
    "complete",
    "direct_uses",
    "fit_screws",
    "validation_problems",
]
