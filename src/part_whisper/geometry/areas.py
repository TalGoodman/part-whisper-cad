"""The held and loaded areas of a part, each only as large as its own feature made it.

When two features lie flush, their faces become one large face in the finished solid, and both names
stand for all of it. The strength check must not hold or load the neighbor as well. So it gets a
copy of the solid in which such a face is divided along the border of the named one. The shape stays
the same, and the exported files are made from the undivided solid.

Owner: geometry.
"""

# OCP comes without type information, so its names can't be checked.
# pyright: reportAttributeAccessIssue=false

from __future__ import annotations

from collections import Counter
from collections.abc import Iterable, Sequence
from dataclasses import dataclass, field, replace
from typing import Any

import cadquery as cq
from OCP.BRepAlgoAPI import BRepAlgoAPI_Common, BRepAlgoAPI_Splitter
from OCP.TopTools import TopTools_ListOfShape

from part_whisper.built_part import BuiltPart
from part_whisper.geometry.build import TrackedPart, build_part
from part_whisper.geometry.kernel import _CAD_ERRORS, CLOSE, _Surface

SAME = 1e-6
"""Volume and surface of the divided solid may differ by this share"""


class FaceError(ValueError):
    """The area of a named face is not clear. The message is written for the user."""


@dataclass(slots=True)
class SeparatedPart(BuiltPart):
    """A part whose held and loaded faces end where their own feature ends."""

    whole: TrackedPart | None = None
    """The part as it is shown and exported"""
    borders: set[Any] = field(default_factory=set)
    """New cadquery.Edge lines inside faces that are one face in the shown part"""


def separate_faces(part: BuiltPart) -> BuiltPart:
    """The same part, with held and loaded faces that don't reach into their neighbors.

    Gives back the part itself when nothing has to be divided. Raises FaceError when it is not clear
    which area belongs to a name.
    """
    if isinstance(part, SeparatedPart):
        return part
    roles = tuple(dict.fromkeys((*part.recipe.faces.fixed, *part.recipe.faces.load)))
    if not roles:
        return part
    tracked = part if isinstance(part, TrackedPart) else _with_record(part)
    known = tracked.separated
    if known is None or known[0] is not part.solid or known[1] != roles:
        known = tracked.separated = (part.solid, roles, _separate(tracked, roles))
    found = known[2]
    return part if found is None else replace(found, recipe=part.recipe, whole=tracked)


def _with_record(part: BuiltPart) -> TrackedPart:
    """The part with the record of how each feature made its faces."""
    built = build_part(part.recipe)
    if not isinstance(built, TrackedPart):
        raise TypeError("the part has no record of how it was built")
    return replace(built, solid=part.solid, named_faces=part.named_faces, problems=part.problems)


def _separate(part: TrackedPart, roles: Sequence[str]) -> SeparatedPart | None:
    tools: list[cq.Shape] = []
    for name in roles:
        for piece in part.named_faces.get(name, []):
            own = _own_area(part, name, piece)
            if own is not None:
                tools += own
    if not tools:
        return None
    try:
        splitter = BRepAlgoAPI_Splitter()
        splitter.SetArguments(_shapes([part.solid]))
        splitter.SetTools(_shapes(tools))
        splitter.Build()
        solids = cq.Shape.cast(splitter.Shape()).Solids()
    except _CAD_ERRORS as error:
        raise _unclear(roles) from error
    if len(solids) != 1 or not _same_shape(solids[0], part.solid):
        raise _unclear(roles)
    solid = solids[0]
    faces: dict[cq.Shape, cq.Face] = {face: face for face in solid.Faces()}

    def now(piece: cq.Face) -> list[cq.Face]:
        """What became of a face of the undivided solid."""
        changed = [cq.Shape.cast(shape) for shape in splitter.Modified(piece.wrapped)]
        images = [faces[shape] for shape in changed or [piece] if shape in faces]
        area = piece.Area()
        if abs(sum(face.Area() for face in images) - area) > SAME * area:
            raise _unclear(roles)
        return images

    named: dict[str, list[Any]] = {}
    borders: list[Any] = []
    for name, pieces in part.named_faces.items():
        found: list[cq.Face] = []
        for piece in pieces:
            images = now(piece)
            if len(images) > 1:
                borders += _shared_edges(images)
                images = [face for face in images if _belongs(part, name, face, name in roles)]
            found += images
        named[name] = list(dict.fromkeys(found))
    for name in roles:
        if part.named_faces.get(name) and not named[name]:
            raise _unclear([name])
    return SeparatedPart(
        recipe=part.recipe,
        recipe_hash=part.recipe_hash,
        solid=solid,
        named_faces=named,
        problems=part.problems,
        borders=set(borders),
    )


def _own_area(part: TrackedPart, name: str, piece: cq.Face) -> list[cq.Shape] | None:
    """The faces that cover only the area which the feature made. None when that is all of it."""
    made = _originals(part, name, piece)
    area = piece.Area()
    for original in made:
        face = original.face
        if (
            abs(face.Area() - area) < SAME * area
            and (face.Center() - piece.Center()).Length < CLOSE
        ):
            return None  # the face is still as it was made
    own = _common(name, piece, made)
    covered = sum(face.Area() for face in own)
    if covered >= area - _slack(piece):
        return None
    if covered <= SAME:
        raise _unclear([name])
    return own


def _originals(part: TrackedPart, name: str, face: cq.Face) -> list[_Surface]:
    """The faces that the feature made in the same surface and at the same place."""
    surface = _Surface(face)
    return [
        other
        for other in part.plan.made.get(name, [])
        if surface.same_surface(other) and not surface.box.IsOut(other.box)
    ]


def _slack(face: cq.Face) -> float:
    """Area of a strip along the whole border that is too narrow to be a real one."""
    lengths: list[float] = [edge.Length() for edge in face.Edges()]
    return CLOSE * sum(lengths)


def _belongs(part: TrackedPart, name: str, face: cq.Face, exact: bool) -> bool:
    """Is this piece of a divided face inside the area that the feature made?

    With `exact`, a piece that is only partly inside is an error.
    """
    covered = sum(piece.Area() for piece in _common(name, face, _originals(part, name, face)))
    slack = _slack(face)
    if exact and slack < covered < face.Area() - slack:
        raise _unclear([name])
    return covered > slack


def _common(name: str, face: cq.Face, made: Sequence[_Surface]) -> list[cq.Shape]:
    """The part of a face that lies inside the original faces."""
    if not made:
        return []
    try:
        common = BRepAlgoAPI_Common()
        common.SetArguments(_shapes([face]))
        common.SetTools(_shapes(original.face for original in made))
        common.SetFuzzyValue(CLOSE)
        common.Build()
        return list(cq.Shape.cast(common.Shape()).Faces())
    except _CAD_ERRORS as error:
        raise _unclear([name]) from error


def _same_shape(solid: cq.Shape, before: cq.Shape) -> bool:
    return (
        solid.isValid()
        and abs(solid.Volume() - before.Volume()) <= SAME * before.Volume()
        and abs(solid.Area() - before.Area()) <= SAME * before.Area()
    )


def _shared_edges(faces: Sequence[cq.Face]) -> list[cq.Edge]:
    """Edges between two pieces of what is one face in the shown part."""
    count = Counter(edge for face in faces for edge in face.Edges())
    return [edge for edge, owners in count.items() if owners > 1]


def _shapes(shapes: Iterable[cq.Shape]) -> TopTools_ListOfShape:
    items = TopTools_ListOfShape()
    for shape in shapes:
        items.Append(shape.wrapped)
    return items


def _unclear(names: Sequence[str]) -> FaceError:
    words = []
    for name in names:
        feature, _, face = name.partition(".")
        words.append(f"“{face.replace('_', ' ')}” of “{feature.replace('_', ' ')}”")
    return FaceError(
        f"It is not clear where the held or loaded area ends: {' and '.join(words)} lies in one "
        "surface with another feature, and the two can't be told apart. Move one of them a little."
    )
