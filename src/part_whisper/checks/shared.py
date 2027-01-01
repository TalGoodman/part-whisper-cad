"""Is the load shared by copies of one feature, such as the arms of a pattern?

The whole load is spread over everything that the loaded face name stands for. With three arms, each
one carries a third, and the person who asked may have meant the load of a single arm.
"""

from __future__ import annotations

from typing import Any

import numpy as np

from part_whisper.built_part import BuiltPart
from part_whisper.checks.solid import Array, distance_to_triangles, match_faces
from part_whisper.checks.stress import StressCase, load_pieces

SMALLEST_SHARE = 0.01
"""A place with less than this share of the load does not count"""

SAMPLES = 200
"""Points per face that tell which copy of the feature made it"""

_Place = tuple[str, int]
"""A feature and the number of its copy"""


def shares_of_load(part: BuiltPart, case: StressCase) -> list[float]:
    """The share of the load that each place carries, largest first.

    Empty when the load does not act on separate copies of one feature. Two areas of one shelf are
    the same place, and so are copies that touch each other.
    """
    plan: Any = getattr(getattr(part, "whole", None) or part, "plan", None)
    if plan is None:
        return []
    numbers = match_faces(part.solid, part.named_faces)
    joined: dict[_Place, _Place] = {}

    def group(place: _Place) -> _Place:
        while joined.setdefault(place, place) != place:
            place = joined[place]
        return place

    carried: dict[int, float] = {}
    owner: dict[int, _Place] = {}
    edges: dict[Any, _Place] = {}
    for name in part.recipe.faces.load:
        copies = _copies(plan.made.get(name, []))
        for number in numbers.get(name, []) if copies else []:
            points, weights = load_pieces(case, number)
            carried[number] = float(weights.sum())
            some = points[np.linspace(0, len(points) - 1, min(len(points), SAMPLES)).astype(int)]
            nearest = np.argmin([distance_to_triangles(some, area) for area in copies.values()], 0)
            places = [(name.partition(".")[0], list(copies)[i]) for i in np.unique(nearest)]
            places += [owner.setdefault(number, places[0])]
            # Areas that share an edge are one place, for example the top and the front of an arm.
            places += [
                edges.setdefault(edge, places[0]) for edge in case.surface.faces[number].Edges()
            ]
            for place in places:
                joined[group(place)] = group(places[0])

    sums: dict[_Place, float] = {}
    features: dict[str, set[_Place]] = {}
    total = sum(carried.values())
    for number, force in carried.items():
        place = group(owner[number])
        sums[place] = sums.get(place, 0.0) + force
    sums = {place: force for place, force in sums.items() if force > SMALLEST_SHARE * total}
    for place in joined:
        if group(place) in sums:
            features.setdefault(place[0], set()).add(group(place))
    if not any(len(groups) > 1 for groups in features.values()):
        return []
    return sorted((force / total for force in sums.values()), reverse=True)


def _copies(made: list[Any]) -> dict[int, Array]:
    """Triangles of the face as each copy of the feature made it."""
    found: dict[int, list[Array]] = {}
    for original in made:
        corners, triangles = original.face.copy().tessellate(0.05)
        points = np.array([corner.toTuple() for corner in corners])
        found.setdefault(original.copy, []).append(points[np.array(triangles, dtype=int)])
    return {copy: np.concatenate(areas) for copy, areas in found.items()}
