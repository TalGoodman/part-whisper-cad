"""Can an example part really be used? These tests try it with things that are not in the recipe."""

from __future__ import annotations

import math

import cadquery as cq
import numpy as np
import numpy.typing as npt
import pytest
from scipy import ndimage

from part_whisper.geometry import build_part
from tests.geometry.parts import example

Array = npt.NDArray[np.float64]
HOLE = 6.35
"""Holes of a usual pegboard in mm"""


def side_view(solid: cq.Shape, step: float = 0.1) -> Array:
    """Points on the outline of a part that has the same shape over its whole width."""
    top = solid.BoundingBox().xmax
    points = []
    for edge in solid.Edges():
        if edge.BoundingBox().xmin < top - 1e-3:
            continue
        count = max(2, math.ceil(edge.Length() / step))
        points += [edge.positionAt(share) for share in np.linspace(0, 1, count)]
    return np.array([(point.y, point.z) for point in points])


def turn_to_remove(hook: cq.Shape, board: float, lower: float, upper: float) -> float | None:
    """Turns and slides the hook out of the board. Returns the turn in degrees, or None.

    The board fills 0 < y < board and has round holes at the heights `lower` and `upper`. A bar as
    wide as the hook has less room at the sides of a round hole than in its middle.
    """
    width = hook.BoundingBox().xlen
    room = math.sqrt(HOLE**2 - width**2) / 2
    outline = side_view(hook)
    pivot = np.array([board / 2, upper + 5])
    across, along = np.arange(-9, 1.01, 0.1), np.arange(-5, 5.01, 0.1)
    reached: npt.NDArray[np.bool_] | None = None
    for degrees in range(0, 91):
        angle = -math.radians(degrees)
        turn = np.array([[math.cos(angle), -math.sin(angle)], [math.sin(angle), math.cos(angle)]])
        y, z = ((outline - pivot) @ turn.T + pivot).T
        free = np.ones((len(across), len(along)), dtype=bool)
        out = np.zeros_like(free)
        for number, move in enumerate(across):
            inside = (y + move > 1e-6) & (y + move < board - 1e-6)
            heights = z[inside, None] + along
            fits = (abs(heights - lower) < room) | (abs(heights - upper) < room)
            free[number] = fits.all(axis=0)
            out[number] = not inside.any() and (y + move).max() <= 0
        if reached is None:
            start = (abs(across)[:, None] < 0.45) & (abs(along) < 0.45)
        else:
            start = ndimage.binary_dilation(reached, iterations=2)
        reached = np.asarray(ndimage.binary_propagation(start & free, mask=free), dtype=bool)
        if (reached & out).any():
            return degrees
        if not reached.any():
            return None
    return None


@pytest.mark.parametrize(
    "sizes",
    [
        {},
        {"board": 3},
        {"board": 7},
        {"board": 7, "peg": 3.6, "thickness": 4.2},
        {"board": 3, "peg": 3.6, "thickness": 4.2, "spacing": 25.8},
    ],
)
def test_the_pegboard_hook_goes_into_the_board_and_stays_there(sizes: dict[str, float]) -> None:
    solid = build_part(example("pegboard_hook", **sizes)).solid
    spacing = sizes.get("spacing", 25.4)
    for board in {3.0, sizes.get("board", 6.5)}:
        turn = turn_to_remove(solid, board, 10, 10 + spacing)
        assert turn is not None, f"can't be put into a board of {board} mm"
        assert turn > 20, "falls out of the board"


def test_a_peg_with_a_sharp_bend_is_found() -> None:
    """The first version of this hook could not be put into the board."""
    height, lip, board = 4.4, 4.0, 4.0
    low, high = 35.4 - height / 2, 35.4 + height / 2
    outline = [(0, 0), (0, 7.8), (board + 1, 7.8), (board + 1, 12.2), (0, 12.2), (0, low)]
    outline += [(9, low), (9, high + lip), (4.6, high + lip), (4.6, high), (0, high)]
    outline += [(0, high + 5), (-7, high + 5), (-7, 0)]
    old = cq.Workplane("YZ").polyline(outline).close().extrude(height).val()
    assert isinstance(old, cq.Shape)
    assert turn_to_remove(old, board, 10, 35.4) is None


@pytest.mark.parametrize("sizes", [{}, {"lean": 45}, {"lean": 15, "channel": 9}, {"plug_room": 25}])
def test_a_phone_with_a_charging_plug_fits_into_the_stand(sizes: dict[str, float]) -> None:
    recipe = example("phone_stand", **sizes)
    value = {parameter.id: parameter.value for parameter in recipe.parameters}
    solid = build_part(recipe).solid
    thick = min(8.0, value["channel"] - 1)
    lean = math.atan2(value["lean"], value["rest_height"] - value["base"])
    shelf = value["base"] + value["plug_room"]
    back = value["lean"] * value["plug_room"] / (value["rest_height"] - value["base"])

    def placed(shape: cq.Shape) -> cq.Shape:
        """From the phone, with its lower back edge at the origin, to its place in the stand."""
        # A phone that leans back stands on its lower back edge.
        turned = shape.rotate(cq.Vector(), cq.Vector(1, 0, 0), -math.degrees(lean))
        return turned.translate(cq.Vector(0, back - 0.05, shelf + 0.05))

    phone = placed(cq.Solid.makeBox(75, thick, 150, cq.Vector(-37.5, -thick, 0)))
    plug = placed(cq.Solid.makeBox(11, 6.5, 22, cq.Vector(-5.5, -thick / 2 - 3.25, -22)))
    for thing, name in ((phone, "phone"), (plug, "plug")):
        assert solid.intersect(thing).Volume() < 0.5, f"the {name} hits the stand"
    assert plug.BoundingBox().zmin > value["base"]
