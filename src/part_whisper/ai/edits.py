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
)
from part_whisper.ai.facts import (
    TO_MM,
    Answer,
    Direction,
    SaidLoad,
    SaidSpace,
    ScrewSize,
    largest_size,
    load_requirement,
    special_use_in,
)
from part_whisper.ai.finish import CLEARANCE, direct_uses, expressions, finish, names_used
from part_whisper.ai.layout import lay_out
from part_whisper.ai.wording import without_claims
from part_whisper.contracts import recipe_hash
from part_whisper.recipe.schema import (
    AnyFeature,
    Hole,
    Ident,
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
    value: Annotated[float, Field(gt=0)]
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


_MATERIAL_WORDS = re.compile(
    r"pla\b|petg|\babs\b|alu|al6061|steel|stahl|s235|metal|plasti|kunststoff|material|"
    r"אלומיניום|פלדה|מתכת|פלסטיק|חומר",
    re.IGNORECASE,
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
    def __init__(self, recipe: Recipe, text: str) -> None:
        self.old = recipe
        self.text = text
        self.data = recipe.model_dump()
        self.features: list[Any] = list(recipe.features)
        self.parameters: list[Parameter] = list(recipe.parameters)
        self.fresh: set[str] = set()
        """Parameters that need a new range and a new measurement"""
        self.touched: set[str] = set()
        """Features that were changed or removed"""
        self.sentences: list[str] = []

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

    def locked(self, what: str, value: str) -> LockedValue:
        return LockedValue(
            [
                f"{what} is locked at {value}, because the user asked for it and the new message "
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
        asked = said.said_change(parameter.value, value, self.text)
        about = said.names_it(self.text, parameter.label, parameter.id)
        if parameter.locked and value != parameter.value and not (asked or about):
            raise self.locked(parameter.label, f"{parameter.value:g}")
        if parameter.locked and parameter.unit == "mm" and not asked and value != parameter.value:
            wanted = said.other_size_said(value, self.text)
            if wanted is not None:
                raise DraftProblem(
                    [f"the user said {wanted:g} mm for {parameter.label}, not {value:g} mm"]
                )
        self.sentences.append(_from_to(parameter, value))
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
            self.parameters = fit_screws([feature], self.parameters)
        return feature

    def add_feature(self, op: AddFeature) -> None:
        if any(feature.id == op.feature.id for feature in self.features):
            raise DraftProblem([f"feature {op.feature.id} exists already. Choose a new id"])
        self.features.append(self.new_parameters(op.feature, op.parameters))
        feature = self.features[-1]
        if isinstance(feature, Hole) and feature.for_screw:
            named = feature.for_screw.casefold() in self.text.casefold()
            if named:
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
        if said.asks_to_remove(self.text):
            return
        for parameter in self.old.parameters:
            if not parameter.locked or said.names_it(self.text, parameter.label, parameter.id):
                continue
            uses = [path for f, path in direct_uses(self.old, parameter.id) if f.id == before.id]
            kept = dict(expressions(after)) if after is not None else {}
            if any(kept.get(path) != parameter.id for path in uses):
                raise self.locked(parameter.label, f"{parameter.value:g}")

    def remove_feature(self, op: RemoveFeature) -> None:
        index = self.position(op.id)
        self.guard_direct_uses(self.features[index], None)
        needed = [f.id for f in self.features if f.id != op.id and op.id in refers_to(f)]
        if needed:
            raise DraftProblem([f"{op.id} can't be removed, because {needed[0]} is built on it"])
        wanted = [s for s in self.data["requirements"]["screws"] if op.id in s["holes"]]
        if wanted and not said.asks_to_remove(self.text):
            raise self.locked(f"The holes for {wanted[0]['size']} screws", "their place")
        del self.features[index]
        self.touched.add(op.id)

    def set_screws(self, op: SetScrews) -> None:
        index = self.position(op.hole)
        hole = self.features[index]
        if not isinstance(hole, Hole):
            raise DraftProblem([f"{op.hole} is not a hole"])
        locked = any(op.hole in s["holes"] for s in self.data["requirements"]["screws"])
        if locked and op.size.casefold() not in self.text.casefold():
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
        self.sentences.append(f"The screw holes now fit {op.size} screws")

    def set_load(self, op: SetLoad) -> None:
        load = SaidLoad(said="", value=op.value, unit=op.unit, direction=op.direction)
        new = load_requirement(load, self.text)
        if new is None:
            raise DraftProblem(["the load is too large"])
        old = self.old.requirements.load
        if old and old.source == "user" and new.source != "user":
            raise self.locked("The load", f"{old.mass_kg:g} kg" if old.mass_kg else "its value")
        if old:
            new = new.model_copy(update={"area": old.area, "constant": old.constant})
        self.data["requirements"]["load"] = new.model_dump()
        self.sentences.append(f"The part must now hold {op.value:g} {op.unit}")

    def set_material(self, op: SetMaterial) -> None:
        named = bool(_MATERIAL_WORDS.search(self.text))
        needs = self.data["requirements"]
        if needs["material_source"] == "user" and not named:
            raise self.locked("The material", needs["material"])
        needs |= {"material": op.material, "material_source": "user" if named else "assumed"}
        self.sentences.append(f"The material is now {op.material}")

    def set_no_supports(self, op: SetNoSupports) -> None:
        self.data["requirements"]["no_supports"] = op.value
        text = "must now print without supports" if op.value else "may now be printed with supports"
        self.sentences.append(f"The part {text}")

    def set_max_size(self, op: SetMaxSize) -> None:
        space = SaidSpace(said="", x=op.x, y=op.y, z=op.z, unit=op.unit)
        size = largest_size(space, self.text)
        if size is None:
            raise DraftProblem(["the user did not name this largest size"])
        self.data["requirements"]["max_size"] = size
        self.sentences.append(
            "The largest size is now " + " x ".join(f"{v:g}" for v in size) + " mm"
        )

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
        known = set(lay_out(self.old).problems)
        problems = [p for p in lay_out(recipe).problems if p not in known]
        if problems:
            raise DraftProblem(problems[:8])
        if recipe_hash(recipe) == recipe_hash(self.old):
            raise DraftProblem(["the operations change nothing"])
        recipe = finish(recipe, frozenset(p.id for p in self.parameters if p.id not in self.fresh))
        return recipe.model_copy(update={"assumptions": self.new_assumptions(recipe)})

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
        own = [
            sentence
            for sentence in self.old.assumptions
            if not sentence.startswith(GENERATED)
            and not stale & set(re.findall(r"\d+(?:\.\d+)?", sentence))
        ]
        return assumptions(recipe, own)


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


def _from_to(parameter: Parameter, value: float) -> str:
    unit = {"mm": " mm", "deg": " degrees", "count": ""}[parameter.unit]
    return f"{parameter.label} changed from {parameter.value:g} to {value:g}{unit}"


def apply(recipe: Recipe, edit: Edit, text: str) -> tuple[Recipe, str]:
    """Carry out the operations. Returns the new recipe and one sentence about the change.

    Raises LockedValue or DraftProblem. The old recipe is never changed.
    """
    if not edit.operations:
        raise DraftProblem(["operations is empty. Name at least one operation"])
    editor = _Editor(recipe, text)
    if recipe.requirements.special_use is None:
        editor.data["requirements"]["special_use"] = special_use_in(text)
    for operation in edit.operations:
        getattr(editor, operation.op)(operation)
    new = editor.result()
    shapes = {"add_feature", "change_feature", "remove_feature"}
    if edit.message.strip() and any(op.op in shapes for op in edit.operations):
        return new, one_sentence(without_claims(edit.message) or "The part was changed.")
    return new, one_sentence("; ".join(editor.sentences))


def one_sentence(text: str) -> str:
    """The first sentence, with a full stop."""
    text = " ".join(text.split())
    first = re.split(r"(?<=[.!?])\s+(?=[^\d\s])", text, maxsplit=1)[0]
    first = cut(first, 280)
    return first if first.endswith((".", "!", "?")) else f"{first}."


def changed_parameters(old: Recipe, new: Recipe) -> list[str]:
    before = old.values()
    return [p.id for p in new.parameters if before.get(p.id) != p.value]
