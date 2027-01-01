"""Sizes of screws and screwdrivers, and the check that a screw can be put in and turned.

Every table names its source. engineering-checks lists them in docs/ENGINEERING.md.

Owner: geometry.
"""

# OCP comes without type information, so its names can't be checked.
# pyright: reportAttributeAccessIssue=false

from __future__ import annotations

import math
from dataclasses import dataclass
from typing import Any

import cadquery as cq
from OCP.Bnd import Bnd_Box
from OCP.BRepBndLib import BRepBndLib
from OCP.BRepClass3d import BRepClass3d_SolidClassifier
from OCP.gp import gp_Pnt
from OCP.TopAbs import TopAbs_State

THREAD = {
    "M2": 2.0,
    "M2.5": 2.5,
    "M3": 3.0,
    "M4": 4.0,
    "M5": 5.0,
    "M6": 6.0,
    "M8": 8.0,
    "M10": 10.0,
}
"""Nominal thread diameter in mm"""

CLEARANCE: dict[str, tuple[float, float, float]] = {
    "M2": (2.2, 2.4, 2.6),
    "M2.5": (2.7, 2.9, 3.1),
    "M3": (3.2, 3.4, 3.6),
    "M4": (4.3, 4.5, 4.8),
    "M5": (5.3, 5.5, 5.8),
    "M6": (6.4, 6.6, 7.0),
    "M8": (8.4, 9.0, 10.0),
    "M10": (10.5, 11.0, 12.0),
}
"""Clearance holes: fine, medium and coarse series, in mm.

Source: ISO 273:1979, table in section 2, read in the identical Indian Standard IS 1821:1987,
https://law.resource.org/pub/in/bis/S01/is.1821.1987.pdf
"""


@dataclass(frozen=True, slots=True)
class Head:
    diameter: float
    height: float


PAN_HEAD: dict[str, Head] = {
    "M2": Head(4.0, 1.6),
    "M2.5": Head(5.0, 2.1),
    "M3": Head(5.6, 2.4),
    "M4": Head(8.0, 3.1),
    "M5": Head(9.5, 3.7),
    "M6": Head(12.0, 4.6),
    "M8": Head(16.0, 6.0),
    "M10": Head(20.0, 7.5),
}
"""Largest head of a pan head screw with a cross recess, used for plain holes.

Source: ISO 7045:2011, table 1, d_k max and k max.
"""

COUNTERSUNK_HEAD: dict[str, float] = {
    "M2": 3.8,
    "M2.5": 4.7,
    "M3": 5.5,
    "M4": 8.4,
    "M5": 9.3,
    "M6": 11.3,
    "M8": 15.8,
    "M10": 18.3,
}
"""Largest head of a countersunk screw, in mm. Source: ISO 7046-1:2011, table 1, d_k actual max."""

CAP_HEAD: dict[str, Head] = {
    "M2": Head(3.98, 2.0),
    "M2.5": Head(4.68, 2.5),
    "M3": Head(5.68, 3.0),
    "M4": Head(7.22, 4.0),
    "M5": Head(8.72, 5.0),
    "M6": Head(10.22, 6.0),
    "M8": Head(13.27, 8.0),
    "M10": Head(16.27, 10.0),
}
"""Largest head of a hexagon socket cap screw with a knurled head, used for counterbored holes.

Source: ISO 4762:1997, table 1, d_k max for knurled heads and k max.
"""

_RECESS = {"M2": 0, "M2.5": 1, "M3": 1, "M4": 2, "M5": 2, "M6": 3, "M8": 4, "M10": 4}
"""Number of the cross recess. Source: ISO 7045:2011, table 1."""

_DRIVER = {0: (3.0, 60.0), 1: (4.5, 75.0), 2: (6.0, 100.0), 3: (8.0, 150.0), 4: (10.0, 200.0)}
"""Blade of a screwdriver: diameter and length in mm for each cross recess number.

Source for the lengths: ISO 8764-2:2004, table 1, series B. Source for the diameters: the blades of
round screwdrivers to ISO 8764 in the Wera 350 PH and Wiha catalogues.
"""

PILOT = (0.70, 0.85)
"""Hole for a screw that cuts its own thread in plastic, as a share of the thread diameter.

Source: Westfield Fasteners, thread-forming screws for plastics, table 2. ABS 0.80, PET 0.75, the
lowest value of all plastics 0.70 and the highest 0.85.
https://westfieldfasteners.co.uk/Standards/ThreadForming-PhilPan30.html
"""


def driver_for(size: str) -> tuple[float, float]:
    """Diameter and length of the screwdriver blade for a screw."""
    return _DRIVER[_RECESS[size]]


@dataclass(frozen=True, slots=True)
class Access:
    """How well a screw can be reached from one side of its hole."""

    head_fits: bool
    driver_fits: bool
    seat_is_whole: bool
    """False when the head hangs over an edge"""

    @property
    def score(self) -> int:
        return 4 * self.head_fits + 2 * self.driver_fits + self.seat_is_whole


def access(
    solid: cq.Shape,
    seat: cq.Vector,
    outward: cq.Vector,
    head: Head,
    driver: tuple[float, float],
    needs_seat: bool,
) -> Access:
    """Look for room above a screw hole in the finished solid.

    `seat` is the centre of the hole on its surface, `outward` the way the screw comes from.
    """
    low = 0.02
    return Access(
        head_fits=_is_free(solid, seat, outward, head.diameter / 2, low, head.height),
        driver_fits=_is_free(
            solid, seat, outward, driver[0] / 2, head.height, head.height + driver[1]
        ),
        seat_is_whole=not needs_seat or _has_seat(solid, seat, outward, head.diameter / 2),
    )


def _is_free(
    solid: cq.Shape, seat: cq.Vector, outward: cq.Vector, radius: float, low: float, high: float
) -> bool:
    """Is a round space above the seat empty?"""
    space = cq.Solid.makeCylinder(radius - 0.01, high - low, seat + outward * low, outward)
    bounds = Bnd_Box()
    BRepBndLib.Add_s(space.wrapped, bounds)
    near = False
    for face in solid.Faces():
        box = Bnd_Box()
        BRepBndLib.Add_s(face.wrapped, box)
        near = near or not box.IsOut(bounds)
    if not near:
        return True
    shared: Any = space.intersect(solid)
    return shared.Volume() < 1e-3


def _has_seat(solid: cq.Shape, seat: cq.Vector, outward: cq.Vector, radius: float) -> bool:
    """Is there material under the whole border of the screw head?"""
    side = cq.Vector(0, 0, 1) if abs(outward.z) < 0.9 else cq.Vector(1, 0, 0)
    u = outward.cross(side).normalized()
    v = outward.cross(u)
    for step in range(16):
        angle = math.tau * step / 16
        point = seat + (u * math.cos(angle) + v * math.sin(angle)) * (radius - 0.05)
        point = point - outward * 0.05
        check = BRepClass3d_SolidClassifier(solid.wrapped, gp_Pnt(point.x, point.y, point.z), 1e-7)
        if check.State() == TopAbs_State.TopAbs_OUT:
            return False
    return True
