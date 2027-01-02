"""Chat changes: small operations on a recipe, never a new recipe.

Values that the user gave are locked. An operation on a locked value only counts when the user's
own message asks for it. This is checked here, no matter what the AI claims.
"""

from __future__ import annotations

import re
from typing import Annotated, Any, Literal

from pydantic import Field, ValidationError

from part_whisper.ai import said
from part_whisper.ai.draft import (
    GENERATED,
    DraftParameter,
    DraftProblem,
    assumptions,
    cut,
    fit_screws,
    give_sliders,
    to_parameter,
    validation_problems,
    wrong_numbers,
)
from part_whisper.ai.facts import (
    DIRECTIONS,
    FOR_ALL,
    TO_MM,
    Answer,
    Direction,
    SaidLoad,
    SaidSpace,
    ScrewSize,
    allows_supports,
    asks_no_supports,
    changed_load,
    largest_size,
    load_requirement,
    mentions_material,
    names_largest_size,
    names_material,
    settle_load,
    special_use_in,
)
from part_whisper.ai.finish import CLEARANCE, direct_uses, expressions, finish, names_used
from part_whisper.ai.layout import Layout, lay_out
from part_whisper.ai.tidy import LOADED_CORNER
from part_whisper.ai.wishes import HALF_A_WEIGHT, own_weight_left_out
from part_whisper.ai.wording import plain_name, words_of_the_ai
from part_whisper.contracts import recipe_hash
from part_whisper.recipe.schema import (
    AnyFeature,
    Hole,
    Ident,
    LoadRequirement,
    Material,
    Parameter,
    Recipe,
)


class SetValue(Answer):
    op: Literal["set_value"] = "set_value"
    parameter: Ident
    value: Annotated[float, Field(ge=-1e5, le=1e5, allow_inf_nan=False)]
    unit: Literal["mm", "cm", "in", "deg", "count"] = "mm"


class AddFeature(Answer):
    op: Literal["add_feature"] = "add_feature"
    feature: AnyFeature
    parameters: Annotated[list[DraftParameter], Field(max_length=20)] = Field(default_factory=list)


class ChangeFeature(Answer):
    """The feature with this id is replaced by the new version."""

    op: Literal["change_feature"] = "change_feature"
    feature: AnyFeature
    parameters: Annotated[list[DraftParameter], Field(max_length=20)] = Field(default_factory=list)


class RemoveFeature(Answer):
    op: Literal["remove_feature"] = "remove_feature"
    id: Ident


class SetScrews(Answer):
    op: Literal["set_screws"] = "set_screws"
    hole: Ident
    size: ScrewSize


class SetLoad(Answer):
    op: Literal["set_load"] = "set_load"
    value: Annotated[float, Field(gt=0, le=1e7)]
    unit: Literal["kg", "g", "lb", "N"]
    direction: Direction = "down"


class SetMaterial(Answer):
    op: Literal["set_material"] = "set_material"
    material: Material


class SetNoSupports(Answer):
    op: Literal["set_no_supports"] = "set_no_supports"
    value: bool


class SetMaxSize(Answer):
    op: Literal["set_max_size"] = "set_max_size"
    x: float
    y: float
    z: float
    unit: Literal["mm", "cm", "in"] = "mm"


Operation = Annotated[
    SetValue
    | AddFeature
    | ChangeFeature
    | RemoveFeature
    | SetScrews
    | SetLoad
    | SetMaterial
    | SetNoSupports
    | SetMaxSize,
    Field(discriminator="op"),
]

EditWish = Literal[
    "change",
    "new_part",
    "make_lighter",
    "assembly",
    "screw_thread",
    "gear",
    "organic_shape",
    "sheet_metal",
    "cad_import",
    "unclear",
]


class Edit(Answer):
    wish: EditWish
    operations: Annotated[list[Operation], Field(max_length=12)] = Field(default_factory=list)
    message: str = ""
    """One sentence for the user"""


class LockedValue(DraftProblem):
    """The AI tried to change something that only the user may change."""


class LoadUnclear(Exception):
    """The user's words can mean several loads. Only the user can choose."""

    def __init__(self, choices: list[str]) -> None:
        super().__init__()
        self.choices = choices


_DIRECTION_WORDS = re.compile(
    r"\b(?:up|upwards?|down|downwards?|left|right|front|forwards?|back|backwards?|sideways"
    r"|from (?:the )?(?:side|above|below)|pulls?|pushes|oben|unten|links|rechts|vorne?|hinten"
    r"|seitlich|zieht|drückt)\b|למעלה|למטה|שמאל|ימין|קדימה|אחורה|הצידה",
    re.IGNORECASE,
)


_OTHER_DETAIL = re.compile(
    r"\b(?:holes?|corners?|edges?|ribs?|walls?|slots?|pockets?|labels?|screws?|lip|rim|feet"
    r"|loch|löcher|bohrung\w*|ecken?|kanten?|rippen?|wand|schlitz\w*|schrauben?)\b"
    r"|חור|פינ|קצה|צלע|קיר|חריץ|בורג|ברגים",
    re.IGNORECASE,
)


def _names_direction(text: str) -> bool:
    """A word such as "left" that belongs to the load, and not to "a hole on the left"."""
    if len(text.split()) <= 6 and not _OTHER_DETAIL.search(text):
        return bool(_DIRECTION_WORDS.search(text))
    return any(
        _DIRECTION_WORDS.search(part)
        and (said.weights(part) or said.about_a_load(part))
        and not _OTHER_DETAIL.search(part)
        for part in re.split(r"[,.;:!?]\s|\b(?:and|und)\b", text)
    )


_OTHER_WAY = {
    "screw": "To change the screw size use set_screws",
    "radius": "To round an edge use add_feature with a fillet",
    "fillet": "To round an edge use add_feature with a fillet",
    "round": "To round an edge use add_feature with a fillet",
    "chamfer": "To bevel an edge use add_feature with a chamfer",
    "load": "To change the load use set_load",
    "material": "To change the material use set_material",
}
"""Small models know set_value best and try it for everything"""


class _Editor:
    def __init__(self, recipe: Recipe, text: str, load_answer: str) -> None:
        self.old = recipe
        self.text = text
        self.load_answer = load_answer
        self.data = recipe.model_dump()
        self.features: list[Any] = list(recipe.features)
        self.parameters: list[Parameter] = list(recipe.parameters)
        self.fresh: set[str] = set()
        """Parameters that need a new range and a new measurement"""
        self.touched: set[str] = set()
        """Features that were changed or removed"""
        self.notes: list[str] = []
        """New assumptions"""

    # ------------------------------------------------------------------ helpers

    def parameter(self, name: str) -> Parameter:
        for parameter in self.parameters:
            if parameter.id == name:
                return parameter
        known = ", ".join(p.id for p in self.parameters)
        hint = next((text for word, text in _OTHER_WAY.items() if word in name.casefold()), "")
        raise DraftProblem([f"there is no parameter {name}. Parameters: {known}. {hint}".strip()])

    def position(self, name: str) -> int:
        for index, feature in enumerate(self.features):
            if feature.id == name:
                return index
        known = ", ".join(f.id for f in self.features)
        raise DraftProblem([f"there is no feature {name}. Features: {known}"])

    def store(self, parameter: Parameter) -> None:
        self.parameters = [parameter if p.id == parameter.id else p for p in self.parameters]

    def locked(self, what: str, value: str = "") -> LockedValue:
        """`what` is a whole sentence when there is no value."""
        kept = f"{what} is locked at {value}" if value else what
        return LockedValue(
            [
                f"{kept}, because the user asked for it and the new message "
                "does not change it. Leave it as it is and use other values"
            ]
        )

    # ------------------------------------------------------------------ operations

    def set_value(self, op: SetValue) -> None:
        parameter = self.parameter(op.parameter)
        value = op.value
        if parameter.unit == "mm":
            value = round(value * TO_MM.get(op.unit, 1.0), 4)
        elif parameter.unit == "count":
            value = float(round(value))
        if abs(value) > 2000:
            raise DraftProblem([f"{parameter.id}: {value:g} is too large"])
        asked = said.said_change(
            parameter.value,
            value,
            self.text,
            parameter.label,
            parameter.id,
            unit=parameter.unit,
        )
        about = said.names_it(self.text, parameter.label, parameter.id)
        if value == parameter.value:
            if asked:
                self.store(parameter.model_copy(update={"source": "user"}))
            return
        if parameter.locked and not (asked or about):
            raise self.locked(_quoted(parameter.label), f"{parameter.value:g}")
        if parameter.locked and parameter.unit == "mm" and not asked:
            wanted = said.other_size_said(value, self.text)
            if wanted is not None:
                raise DraftProblem(
                    [f"the user said {wanted:g} mm for {parameter.label}, not {value:g} mm"]
                )
        if not parameter.min <= value <= parameter.max:
            self.fresh.add(parameter.id)
        self.store(
            Parameter.model_validate(
                parameter.model_dump()
                | {
                    "value": value,
                    "min": min(parameter.min, value),
                    "max": max(parameter.max, value),
                    "source": "user" if asked else "assumed",
                }
            )
        )

    def new_parameters(self, feature: Any, drafts: list[DraftParameter]) -> Any:
        known = {p.id: p for p in self.parameters}
        # A new size in a short message is what the user just said, whatever the AI calls it.
        fresh = [
            draft.model_copy(update={"asked": "exact"}) for draft in drafts if draft.id not in known
        ]
        for draft in drafts:
            if draft.id in known and to_parameter(draft, self.text).value != known[draft.id].value:
                raise DraftProblem(
                    [f"parameter {draft.id} exists already. Use set_value, or choose a new name"]
                )
        everything = [
            *(DraftParameter(id=p.id, label=p.label, value=p.value) for p in known.values()),
            *fresh,
        ]
        (feature,), everything = give_sliders([feature], everything, self.text)
        used = names_used(feature)
        added = [
            to_parameter(d, self.text) for d in everything if d.id not in known and d.id in used
        ]
        self.parameters += added
        self.fresh |= {p.id for p in added}
        if isinstance(feature, Hole) and str(feature.diameter) in {p.id for p in added}:
            self.parameters = fit_screws([feature], self.parameters, self.text)
        return feature

    def add_feature(self, op: AddFeature) -> None:
        if any(feature.id == op.feature.id for feature in self.features):
            raise DraftProblem([f"feature {op.feature.id} exists already. Choose a new id"])
        self.features.append(self.new_parameters(op.feature, op.parameters))
        feature = self.features[-1]
        if isinstance(feature, Hole) and feature.for_screw:
            known = self.data["requirements"]["screws"]
            same = next((s for s in known if s["size"] == feature.for_screw), None)
            if same and len(same["holes"]) < 20:
                same["holes"] = [*same["holes"], feature.id]  # `recount` adds them up
            elif said.names_screw(self.text, feature.for_screw):
                count = len(feature.at)
                wanted = {"size": feature.for_screw, "count": count, "holes": [feature.id]}
                self.data["requirements"]["screws"].append(wanted)

    def change_feature(self, op: ChangeFeature) -> None:
        index = self.position(op.feature.id)
        before = self.features[index]
        after = self.new_parameters(op.feature, op.parameters)
        self.guard_direct_uses(before, after)
        self.features[index] = after
        self.touched.add(after.id)

    def guard_direct_uses(self, before: Any, after: Any | None) -> None:
        """A locked size must stay where it was, or the lock would be empty."""
        if after is None and said.asks_to_remove(self.text):
            return
        for parameter in self.old.parameters:
            if not parameter.locked or said.names_it(self.text, parameter.label, parameter.id):
                continue
            uses = [path for f, path in direct_uses(self.old, parameter.id) if f.id == before.id]
            kept = dict(expressions(after)) if after is not None else {}
            if any(kept.get(path) != parameter.id for path in uses):
                raise self.locked(_quoted(parameter.label), f"{parameter.value:g}")

    def remove_feature(self, op: RemoveFeature) -> None:
        index = self.position(op.id)
        self.guard_direct_uses(self.features[index], None)
        needed = [f.id for f in self.features if f.id != op.id and op.id in refers_to(f)]
        if needed:
            raise DraftProblem([f"{op.id} can't be removed, because {needed[0]} is built on it"])
        wanted = [s for s in self.data["requirements"]["screws"] if op.id in s["holes"]]
        if wanted and not said.asks_to_remove(self.text):
            raise self.locked(f"The holes for {wanted[0]['size']} screws have to stay")
        del self.features[index]
        self.touched.add(op.id)

    def set_screws(self, op: SetScrews) -> None:
        index = self.position(op.hole)
        hole = self.features[index]
        if not isinstance(hole, Hole):
            raise DraftProblem([f"{op.hole} is not a hole"])
        locked = any(op.hole in s["holes"] for s in self.data["requirements"]["screws"])
        if locked and not said.names_screw(self.text, op.size):
            raise self.locked("The screw size", str(hole.for_screw))
        name = str(hole.diameter)
        fine, medium, coarse = CLEARANCE[op.size]
        if name not in {p.id for p in self.parameters}:
            hole = hole.model_copy(update={"diameter": medium})
            hole = self.new_parameters(hole, [])
            name = str(hole.diameter)
        update = {"value": medium, "min": fine, "max": coarse, "source": "standard", "step": 0.1}
        self.store(Parameter.model_validate(self.parameter(name).model_dump() | update))
        self.features[index] = Hole.model_validate(hole.model_dump() | {"for_screw": op.size})
        for screws in self.data["requirements"]["screws"]:
            if op.hole in screws["holes"]:
                screws |= {"size": op.size, "said": None}

    def set_load(self, op: SetLoad) -> None:
        old = self.old.requirements.load
        asked = SaidLoad(said="", value=op.value, unit=op.unit, direction=op.direction)
        text, replaced = said.without_old_weights(self.text)
        texts = [self.load_answer, text]
        new, choices = (
            changed_load(asked, old, text) if old and not self.load_answer else (None, [])
        )
        if new is None and not choices:
            load, choices = settle_load(asked, texts, sure=bool(self.load_answer))
            new = load_requirement(load, " . ".join(texts))
        if choices:
            raise LoadUnclear(choices)
        if new is None and said.own_weight(self.load_answer or text):
            raise DraftProblem(
                ["the weight is the one of the part itself, and no load. Leave set_load out"]
            )
        if new is None:
            raise DraftProblem(["the load is outside the limits of PartWhisper"])
        if old:
            keep = {"area": old.area, "constant": old.constant}
            if not _names_direction(self.text):
                keep["direction"] = old.direction
            new = new.model_copy(update=keep)
            same = (new.mass_kg, new.force_n) == (old.mass_kg, old.force_n)
            if same and new.source != "user":
                new = old.model_copy(update={"direction": new.direction})
            elif not same and old.source == "user":
                if new.source != "user":
                    raise self.locked("The load", load_in_words(old))
                # "For a 3 kg bag" in a message about a label is no new load for the part.
                sure = self.load_answer or said.about_a_load(self.text) or _is(old, replaced)
                if not sure:
                    raise LoadUnclear([f"{_amount(new)} in all", f"{_amount(old)} in all"])
                # "Target weight 200 g" for a part that holds 5 kg is rather about the part itself.
                much_less = _newtons(new) * 10 < _newtons(old)
                if much_less and not said.is_carried(self.text) and not self.load_answer:
                    own = f"It may weigh at most {_amount(new)} itself"
                    raise LoadUnclear([f"{_amount(new)} in all", own])
        elif new.source != "user" and not said.carries(self.text):
            raise DraftProblem(["the user named no load. Leave set_load out"])
        self.data["requirements"]["load"] = new.model_dump()
        found = said.weights(" . ".join(texts))
        if len(found) == 1 and said.for_each(found[0], text) is None:
            self.notes.append(FOR_ALL)

    def set_material(self, op: SetMaterial) -> None:
        needs = self.data["requirements"]
        named = names_material(self.text, op.material)
        if op.material == needs["material"]:
            needs["material_source"] = "user" if named else needs["material_source"]
            return
        if needs["material_source"] == "user" and not named:
            raise self.locked("The material", needs["material"])
        if not named and mentions_material(self.text):
            raise DraftProblem([f"the user did not ask for a part of {op.material}"])
        needs |= {"material": op.material, "material_source": "user" if named else "assumed"}

    def set_no_supports(self, op: SetNoSupports) -> None:
        needs = self.data["requirements"]
        if needs["no_supports"] == op.value:
            return
        if needs["no_supports"] and not allows_supports(self.text):
            raise self.locked("The part has to print without supports")
        if op.value and not asks_no_supports(self.text):
            raise DraftProblem(["the user said nothing about supports. Leave set_no_supports out"])
        needs["no_supports"] = op.value

    def set_max_size(self, op: SetMaxSize) -> None:
        space = SaidSpace(said="", x=op.x, y=op.y, z=op.z, unit=op.unit)
        size = largest_size(space, self.text)
        if size is None or not names_largest_size(size, self.text):
            raise DraftProblem(["the user named no such largest size. Leave set_max_size out"])
        self.data["requirements"]["max_size"] = size

    # ------------------------------------------------------------------ the result

    def result(self) -> Recipe:
        used = set().union(*(names_used(feature) for feature in self.features))
        before = {p.id for p in self.old.parameters}
        was_used = set().union(*(names_used(feature) for feature in self.old.features))
        self.parameters = [
            p for p in self.parameters if p.id in used or (p.id in before and p.id not in was_used)
        ]
        self.forget_removed()
        data = self.data | {
            "parameters": [p.model_dump() for p in self.parameters],
            "features": [f.model_dump() for f in self.features],
        }
        try:
            recipe = Recipe.model_validate(data)
        except ValidationError as error:
            raise DraftProblem(validation_problems(error)) from None
        before, layout = lay_out(self.old), lay_out(recipe)
        known = set(before.problems)
        problems = [p for p in layout.problems if p not in known]
        if problems:
            raise DraftProblem(problems[:8])
        if recipe_hash(recipe) == recipe_hash(self.old) and not self.load_answer:
            raise DraftProblem(["the operations change nothing"])
        self.recount(recipe, before, layout)
        if wrong_numbers(recipe.summary, recipe, layout):
            recipe = recipe.model_copy(update={"summary": f"{recipe.name}."})
        recipe = finish(recipe, frozenset(p.id for p in self.parameters if p.id not in self.fresh))
        return recipe.model_copy(update={"assumptions": self.new_assumptions(recipe)})

    def recount(self, recipe: Recipe, before: Layout, layout: Layout) -> None:
        """The number of screw holes that the user wants follows a change that the user wants."""
        for screws in recipe.requirements.screws:
            there = sum(layout.copies.get(name, 0) for name in screws.holes)
            was = sum(before.copies.get(name, 0) for name in screws.holes)
            if there == was:
                continue
            fewer = there < screws.count and not said.said_plain(there, self.text)
            if fewer and not said.asks_to_remove(self.text):
                raise self.locked(f"The number of {screws.size} screw holes", str(screws.count))
            screws.count, screws.said = max(1, there), None

    def forget_removed(self) -> None:
        """Drop every reference to a feature that is gone, and measure changed ones again."""
        ids = {feature.id for feature in self.features}
        gone = {name for name in self.touched if name not in ids}
        for parameter in self.parameters:
            if parameter.measure and measured_on(parameter.measure) & self.touched:
                self.fresh.add(parameter.id)
                self.store(parameter.model_copy(update={"measure": None}))
        needs = self.data["requirements"]
        for screws in needs["screws"]:
            screws["holes"] = [name for name in screws["holes"] if name not in gone]
        needs["screws"] = [screws for screws in needs["screws"] if screws["holes"]]
        known = {parameter.id for parameter in self.parameters}
        needs["dimensions"] = [
            d
            for d, old in zip(needs["dimensions"], self.old.requirements.dimensions, strict=True)
            if not measured_on(old.measure) & gone
            and {goal for goal in old.goals() if isinstance(goal, str)} <= known
        ]
        for role in ("fixed", "load"):
            faces = self.data["faces"][role]
            self.data["faces"][role] = [f for f in faces if f.split(".", 1)[0] not in gone]

    def new_assumptions(self, recipe: Recipe) -> list[str]:
        stale = {
            f"{old.value:g}"
            for old in self.old.parameters
            if old.id not in {p.id for p in recipe.parameters}
            or recipe.parameter(old.id).value != old.value
        }
        new_load = recipe.requirements.load != self.old.requirements.load
        own = [
            sentence
            for sentence in self.old.assumptions
            if not sentence.startswith(GENERATED)
            and not stale & set(re.findall(r"\d+(?:\.\d+)?", sentence))
            and not (new_load and _about_a_load(sentence))
        ]
        return assumptions(recipe, [*self.notes, *own])


_LOAD_WORDS = re.compile(r"\bloads?\b|\bweigh|\bcarr(?:y|ies)\b|\bforce", re.IGNORECASE)


def _about_a_load(sentence: str) -> bool:
    """A sentence that named the old load says nothing true about the new one."""
    return bool(said.weights(sentence) or _LOAD_WORDS.search(sentence)) and sentence not in KEPT


KEPT = (LOADED_CORNER,)


def refers_to(feature: Any) -> set[str]:
    """Ids of the features that this feature is built on."""
    found: set[str] = set()

    def visit(name: str, value: Any) -> None:
        if isinstance(value, dict):
            for key, item in value.items():
                visit(key, item)
        elif isinstance(value, list):
            for item in value:
                visit(name, item)
        elif isinstance(value, str):
            if name in {"on", "between", "faces", "face", "open"}:
                found.add(value.split(".", 1)[0])
            elif name in {"of", "feature"}:
                found.add(value)

    visit("", feature.model_dump())
    return found


def measured_on(measure: Any) -> set[str]:
    return refers_to(measure)


# --------------------------------------------------------------------------- what changed


def load_in_words(load: LoadRequirement) -> str:
    """The checked number. In the words of the user when these have another unit."""
    text = _amount(load)
    own = said.weights(load.said or "")
    if len(own) != 1 or str(own[0]) == text:
        return text
    # "2 kg on each of the five hooks": the check uses all of them together.
    return f"{own[0]} ({text})" if _is(load, load.said or "") else f"{text} ({own[0]} for each)"


def _amount(load: LoadRequirement) -> str:
    return f"{load.mass_kg:g} kg" if load.mass_kg else f"{load.force_n:g} N"


def _newtons(load: LoadRequirement) -> float:
    return load.force_n or (load.mass_kg or 0) * said.GRAVITY


def _is(load: LoadRequirement, text: str) -> bool:
    """The only weight in the text is this load."""
    found = said.weights(text)
    newtons = _newtons(load)
    return len(found) == 1 and abs(found[0].newtons - newtons) <= 0.03 * newtons


def way_in_words(load: LoadRequirement) -> str:
    """The direction of the load. It changes the strength a lot, so it is always named."""
    name = next((n for n, d in DIRECTIONS.items() if tuple(d) == tuple(load.direction)), "")
    words = {
        "down": "pressing down",
        "up": "pulling up",
        "front": "pulling to the front",
        "back": "pressing to the back",
        "left": "pressing to the left",
        "right": "pressing to the right",
    }
    return f", {words[name]}" if name in words else ", in the same direction as before"


def _quoted(name: str) -> str:
    """A name of the AI or of a file. The marks show that it is not our own sentence."""
    return f"“{cut(re.sub('[“”"]', '', plain_name(name, 'a feature')), 60)}”"


def _features_that_changed(old: Recipe, new: Recipe) -> list[str]:
    """Every added, changed and removed feature by its name, whatever the AI says about it."""
    skip = {"for_screw"}  # `_screw_changes` tells this one
    before = {f.id: f.model_dump(exclude=skip) for f in old.features}
    after = {f.id: f.model_dump(exclude=skip) for f in new.features}
    groups = {
        "added": [name for name in after if name not in before],
        "changed": [name for name in after if name in before and after[name] != before[name]],
        "removed": [name for name in before if name not in after],
    }
    return [
        f"{verb}: {', '.join(_quoted(name) for name in names)}"
        for verb, names in groups.items()
        if names
    ]


def _from_to(old: Parameter, new: Parameter) -> str:
    unit = {"mm": " mm", "deg": " degrees", "count": ""}[new.unit]
    return f"{_quoted(new.label)} changed from {old.value:g} to {new.value:g}{unit}"


def _screw_changes(old: Recipe, new: Recipe) -> dict[str, str]:
    found: dict[str, str] = {}
    left = list(old.requirements.screws)
    told: set[str] = set()
    for number, wanted in enumerate(new.requirements.screws, 1):
        was = next((s for s in left if set(s.holes) & set(wanted.holes)), None)
        plural = "hole" if wanted.count == 1 else "holes"
        if was is None:
            found[f"screws_{number}"] = f"New: {wanted.count} {plural} for {wanted.size} screws"
        else:
            left.remove(was)
            if was.count != wanted.count:
                are = "is" if wanted.count == 1 else "are"
                text = f"There {are} now {wanted.count} {plural} for {wanted.size} screws"
            elif was.size != wanted.size:
                text = f"The screw holes now fit {wanted.size} screws"
            else:
                continue
            found[f"screws_{number}"] = text
        told |= set(wanted.holes)
    for wanted in left:
        if not set(wanted.holes) & told:
            found["screws"] = f"The holes for {wanted.size} screws are gone"
    sizes = {f.id: f.for_screw for f in old.features if isinstance(f, Hole)}
    for hole in new.features:
        if not isinstance(hole, Hole) or not hole.for_screw or hole.id in told:
            continue
        if sizes.get(hole.id, hole.for_screw) != hole.for_screw:
            found[f"hole_{hole.id}"] = f"The screw holes now fit {hole.for_screw} screws"
    return found


def _needs_that_changed(old: Recipe, new: Recipe) -> dict[str, str]:
    """A sentence for each requirement that is not what it was, by the id of its row."""
    was, now = old.requirements, new.requirements
    found: dict[str, str] = {}
    if now.load and (was.load is None or _amount_and_way(was.load) != _amount_and_way(now.load)):
        found["load"] = f"The part must now hold {load_in_words(now.load)}{way_in_words(now.load)}"
    elif was.load and not now.load:
        found["load"] = "The part has no load any more"
    if was.material != now.material:
        found["material"] = f"The material is now {now.material}"
    if was.no_supports != now.no_supports:
        found["no_supports"] = (
            "The part must now print without supports"
            if now.no_supports
            else "The part may now be printed with supports"
        )
    if was.max_size != now.max_size and now.max_size:
        size = " x ".join(f"{v:g}" for v in now.max_size)
        found["max_size"] = f"The largest size is now {size} mm"
    if was.special_use != now.special_use:
        found["special_use"] = "The strength is not rated for this use"
    return found | _screw_changes(old, new)


def _amount_and_way(load: LoadRequirement) -> tuple[Any, ...]:
    return load.mass_kg, load.force_n, *load.direction


def changed_requirements(old: Recipe, new: Recipe) -> list[str]:
    """The requirements that are not what they were, by the ids of their rows in the table."""
    found = [name for name in _needs_that_changed(old, new) if not name.startswith("hole_")]
    before, after = old.values(), new.values()
    known = [d.model_dump() for d in old.requirements.dimensions]
    for number, wanted in enumerate(new.requirements.dimensions, 1):
        names = [goal for goal in wanted.goals() if isinstance(goal, str)]
        moved = any(before.get(name) != after.get(name) for name in names)
        if moved or wanted.model_dump() not in known:
            found.append(f"dimension_{number}")
    return found


def what_changed(old: Recipe, new: Recipe) -> str:
    """Our own sentence about every requirement and size that changed. Empty when none did."""
    before = {parameter.id: parameter for parameter in old.parameters}
    found = list(_needs_that_changed(old, new).values())
    found += [
        _from_to(before[p.id], p)
        for p in new.parameters
        if p.id in before and before[p.id].value != p.value
    ]
    text = "; ".join(dict.fromkeys(" ".join(item.split()) for item in found))
    return f"{text}." if text else ""


_NOT_FOR_THE_AI = re.compile(
    r"\d\s*(?:kg|g|lbs?|n|newtons?|kilos?|pounds?)\b|\bload|\bweigh|\bmaterial|\bsupports?\b"
    r"|\b(?:pla|petg|abs|alumini?um|steel|metal|plastic)\b",
    re.IGNORECASE,
)


def _about_the_shape(message: str, old: Recipe, new: Recipe, text: str) -> str:
    """What the AI says about a new or removed feature. Everything that our own code can tell is
    left to `what_changed`, and a number must be one of the part or of the user."""
    sentence = one_sentence(words_of_the_ai(message)) if message.strip() else ""
    angles = {round(abs(value), 3) for value in new.values().values()}
    angles |= {round(m.value, 3) for m in said.mentions(text)}
    turned = (m.value for m in said.mentions(sentence) if m.measure == "deg")
    if len(sentence) < 2 or _NOT_FOR_THE_AI.search(sentence):
        return ""
    if any(round(angle, 3) not in angles for angle in turned):
        return ""
    rest = _ADDED.sub(" ", sentence)
    if _wrong_count(sentence, old, new) or wrong_numbers(rest, new, lay_out(new), text):
        return ""
    return sentence


_ADDED = re.compile(
    r"\badd(?:s|ed)?\b(?: [a-z]+){0,2}? (\d{1,3}|two|three|four|five|six|eight|ten|one|a)"
    r" (?:[a-z0-9-]+ ){0,3}?holes?\b",
    re.IGNORECASE,
)


def _wrong_count(sentence: str, old: Recipe, new: Recipe) -> bool:
    """ "Added two holes" although the part has four more, or none."""
    match = _ADDED.search(sentence)
    count = None
    if match:
        count = 1 if match[1].lower() == "a" else said.number_in(match[1])
    return count is not None and count != _holes(new) - _holes(old)


def _holes(recipe: Recipe) -> int:
    layout = lay_out(recipe)
    return sum(layout.copies.get(f.id, 1) for f in recipe.features if isinstance(f, Hole))


def apply(recipe: Recipe, edit: Edit, text: str, load_answer: str = "") -> tuple[Recipe, str]:
    """Carry out the operations. Returns the new recipe and a short text about the change.

    Raises LockedValue, DraftProblem or LoadUnclear. The old recipe is never changed.
    `load_answer` is the answer to the question which load is meant.
    """
    if not edit.operations:
        raise DraftProblem(["operations is empty. Name at least one operation"])
    editor = _Editor(recipe, text, load_answer)
    if recipe.requirements.special_use is None:
        editor.data["requirements"]["special_use"] = special_use_in(text)
    for operation in edit.operations:
        getattr(editor, operation.op)(operation)
    new = editor.result()
    shapes = {"add_feature", "change_feature", "remove_feature"}
    told = what_changed(recipe, new)
    features = "; ".join(_features_that_changed(recipe, new))
    shape = ""
    if any(op.op in shapes for op in edit.operations):
        shape = _about_the_shape(edit.message, recipe, new, text)
    if shape and features:
        shape = f"{shape.removesuffix('.')} ({features})."
    elif features:
        shape = f"{features[0].upper()}{features[1:]}."
    told = f"{shape} {told}".strip()
    told = told or "The part already has these values."
    return new, f"{told}{_weights_left_out(recipe, new, load_answer or text)}"


def _weights_left_out(old: Recipe, new: Recipe, text: str) -> str:
    own = own_weight_left_out(text, new.requirements.load)
    return f" Not done as you asked: {own}." if own else _load_left_out(old, new, text)


def _load_left_out(old: Recipe, new: Recipe, text: str) -> str:
    """ "I want to put a 20 kg TV on it": said when the AI has passed over the load."""
    text, _ = said.without_old_weights(text)
    load = new.requirements.load
    found = [w for w in said.weights(text) if not (load and _is(load, str(w)))]
    if load != old.requirements.load:
        return ""
    if not found:
        half = said.has_half_a_weight(text)
        return f" Not done as you asked: {HALF_A_WEIGHT}." if half else ""
    still = f"the load is still {_amount(load)}" if load else "PartWhisper found no load in it"
    return f" Not done as you asked: a check with {found[0]} ({still})."


def used_load(load: LoadRequirement | None) -> str:
    """Says which load the check uses. No rule reads every sentence right, and an AI can guess a
    load from "a shelf for books", so the user always sees it."""
    return f" The strength check uses {load_in_words(load)}." if load else ""


def one_sentence(text: str) -> str:
    """The first sentence, with a full stop."""
    text = " ".join(text.split())
    first = re.split(r"(?<=[.!?])\s+(?=[^\d\s])", text, maxsplit=1)[0]
    first = cut(first, 280)
    return first if first.endswith((".", "!", "?")) else f"{first}."


def changed_parameters(old: Recipe, new: Recipe) -> list[str]:
    before = old.values()
    return [p.id for p in new.parameters if before.get(p.id) != p.value]
