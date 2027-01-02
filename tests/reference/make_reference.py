"""Builds the three reference parts without using any PartWhisper code.

The parts are modelled by hand in plain CadQuery and checked against volumes that were calculated by
hand. The geometry tests compare the recipe builds with these files.

Run it again only when a reference part is changed on purpose:
    uv run python tests/reference/make_reference.py
"""

from __future__ import annotations

import json
import math
import re
from pathlib import Path

import cadquery as cq
import trimesh

HERE = Path(__file__).parent
PI = math.pi


def wall_bracket() -> tuple[cq.Workplane, float]:
    # The wall is at the back (+Y). Side view in the YZ plane, pushed along X.
    side = [(25, 0), (25, 60), (20, 60), (20, 5), (-25, 5), (-25, 0)]
    part = cq.Workplane("YZ").polyline(side).close().extrude(60).translate((-30, 0, 0))
    rib = cq.Workplane("YZ").polyline([(20, 5), (-20, 5), (20, 40)]).close().extrude(5)
    part = part.union(rib.translate((-30, 0, 0)))
    for x in (-18, 18):
        drill = cq.Workplane("XZ").center(x, 50).circle(2.25).extrude(-40)
        part = part.cut(drill)
    volume = 60 * (60 * 5 + 45 * 5) + 0.5 * 40 * 35 * 5 - 2 * PI / 4 * 4.5**2 * 5
    return part, volume


def flange() -> tuple[cq.Workplane, float]:
    # One outline turned around Z, then four drilled holes.
    outline = [(10, 0), (40, 0), (40, 8), (20, 8), (20, 24), (19, 25), (10, 25)]
    part = cq.Workplane("XZ").polyline(outline).close().revolve(360, (0, 0, 0), (0, 1, 0))
    for angle in range(0, 360, 90):
        x, y = 30 * math.cos(math.radians(angle)), 30 * math.sin(math.radians(angle))
        part = part.cut(cq.Workplane("XY").center(x, y).circle(3.3).extrude(30))
    chamfer = PI * (20 * 1**2 - 1**3 / 3)
    volume = PI * (40**2 * 8 + 20**2 * 17 - 10**2 * 25 - 4 * 3.3**2 * 8) - chamfer
    return part, volume


def electronics_box() -> tuple[cq.Workplane, float]:
    def rounded(x: float, y: float, z: float, radius: float) -> cq.Workplane:
        box = cq.Workplane("XY").box(x, y, z, centered=(True, True, False))
        return box.edges("|Z").fillet(radius)

    part = rounded(80, 60, 30, 3).cut(rounded(76, 56, 40, 1).translate((0, 0, 2)))
    for x in (-31, 31):
        for y in (-21, 21):
            post = cq.Workplane("XY", origin=(x, y, 2)).circle(3).extrude(5)
            part = part.union(post)
            part = part.cut(cq.Workplane("XY", origin=(x, y, 2)).circle(1.25).extrude(10))
    part = part.cut(cq.Workplane("YZ", origin=(37.5, 0, 15)).slot2D(12, 5).extrude(5))
    label = cq.Workplane("XZ", origin=(0, -29.2, 15)).rect(30, 8).extrude(5).edges("|Y").fillet(1)
    part = part.cut(label)

    def area(x: float, y: float, radius: float) -> float:
        return x * y - (4 - PI) * radius**2

    volume = area(80, 60, 3) * 30 - area(76, 56, 1) * 28
    volume += 4 * (PI * 9 * 5 - PI * 1.25**2 * 5)
    volume -= (7 * 5 + PI * 2.5**2) * 2 + area(30, 8, 1) * 0.8
    return part, volume


EXPECTED = {
    "wall_bracket": {
        "holes": [{"feature": "screw_holes", "count": 2, "diameter": 4.5}],
        "parameters": {
            "width": 60, "height": 60, "depth": 50, "thickness": 5, "rib_thickness": 5,
            "hole_diameter": 4.5, "hole_edge": 12, "hole_top": 10,
        },
    },
    "flange": {
        "holes": [
            {"feature": "bore", "count": 1, "diameter": 20},
            {"feature": "bolt_holes", "count": 4, "diameter": 6.6},
        ],
        "parameters": {
            "plate_diameter": 80, "plate_thickness": 8, "hub_diameter": 40, "total_height": 25,
            "bore_diameter": 20, "bolt_circle": 60, "bolt_hole": 6.6, "chamfer_size": 1,
        },
    },
    "electronics_box": {
        "holes": [{"feature": "posts", "count": 4, "diameter": 2.5}],
        "parameters": {
            "length": 80, "width": 60, "height": 30, "wall": 2, "corner_radius": 3,
            "post_diameter": 6, "post_height": 5, "post_inset": 9, "cable_width": 12,
        },
    },
}  # fmt: skip


def main() -> None:
    for name, build in {
        "wall_bracket": wall_bracket,
        "flange": flange,
        "electronics_box": electronics_box,
    }.items():
        part, by_hand = build()
        solid = part.solids().val()
        if not isinstance(solid, cq.Shape):
            raise SystemExit(f"{name}: no solid")
        box = solid.BoundingBox()
        volume = solid.Volume()
        if len(part.solids().vals()) != 1 or not solid.isValid():
            raise SystemExit(f"{name}: not one valid solid")
        if abs(volume - by_hand) > by_hand * 1e-5:
            raise SystemExit(f"{name}: volume {volume:.3f}, by hand {by_hand:.3f}")
        cq.exporters.export(cq.Workplane(solid), str(HERE / f"{name}.step"))
        cq.exporters.export(cq.Workplane(solid), str(HERE / f"{name}.stl"), tolerance=0.05)
        step = HERE / f"{name}.step"
        text = re.sub(
            r"(FILE_NAME\('[^']*',')[^']*'", r"\g<1>2027-01-01T00:00:00'", step.read_text()
        )
        step.write_text(text, newline="\n")
        mesh = trimesh.load_mesh(HERE / f"{name}.stl")
        expected = {
            "volume_mm3": round(by_hand, 3),
            "area_mm2": round(solid.Area(), 3),
            "size": [round(v, 4) for v in (box.xlen, box.ylen, box.zlen)],
            "box_min": [round(v, 4) for v in (box.xmin, box.ymin, box.zmin)],
            "center_of_mass": [round(v, 4) for v in solid.Center().toTuple()],
            **EXPECTED[name],
        }
        (HERE / f"{name}.expected.json").write_text(
            json.dumps(expected, indent=2) + "\n", newline="\n"
        )
        print(f"{name}: {volume:.2f} mm3, by hand {by_hand:.2f}, closed mesh {mesh.is_watertight}")


if __name__ == "__main__":
    main()
