"""Sizes of common standard things, as plain data with their sources.

A text names "a NEMA 17 motor" and no sizes, and a small model remembers them only now and then. Our
own code knows them: it tells the AI, puts them into the plan, and checks the finished part.
Nominal sizes of the things themselves. Room for a good fit is added when the part is made.
"""

from __future__ import annotations

import re
from dataclasses import dataclass


@dataclass(frozen=True, slots=True)
class Standard:
    """Something that is screwed on, or something that goes into the part."""

    name: str
    spacing: float = 0.0
    """Side of the square on whose corners the four screws sit"""
    screw: str = ""
    opening: float = 0.0
    """Round opening that the thing needs in the middle of the screws"""
    face: float = 0.0
    """Side of its own square face"""
    diameter: float = 0.0
    """Width of a round thing that goes into the part"""
    length: float = 0.0
    """Its length, or the width of a bearing"""
    bore: float = 0.0

    @property
    def sentence(self) -> str:
        """For the AI, and word for word for the user."""
        if self.spacing:
            middle = f", and a round opening of {self.opening:g} mm in the middle"
            return (
                f"{self.name}: four {self.screw} screws in the corners of a square, "
                f"{self.spacing:g} "
                f"mm apart{middle if self.opening else ''}. Its own face is {self.face:g} x "
                f"{self.face:g} mm"
            )
        bore = f", with a bore of {self.bore:g} mm" if self.bore else ""
        long = f" and {self.length:g} mm long" if self.length else ""
        return f"{self.name}: {self.diameter:g} mm in diameter{long}{bore}"


# Face, collar and hole spacing of stepper motors: nema_steppers.scad of BOSL2
# (https://github.com/BelfrySCAD/BOSL2), with the spacing of NEMA 17 and 23 also in the RepRap wiki
# (https://www.reprap.org/wiki/NEMA_Motor) as 31.0 and 47.1 mm. NEMA ICS 16 itself is in inches:
# 1.856 inch = 47.14 mm. NEMA 23 has through holes of 5 mm. The collar (22 or 38.1 mm) needs air.
_MOTORS = {
    "14": Standard("NEMA 14 stepper motor", 26.0, "M3", 22.5, 35.2),
    "17": Standard("NEMA 17 stepper motor", 31.0, "M3", 22.5, 42.3),
    "23": Standard("NEMA 23 stepper motor", 47.14, "M5", 38.6, 57.0),
}
# VESA MIS-D: 75 x 75 and 100 x 100 mm with M4 screws.
# https://en.wikipedia.org/wiki/Flat_Display_Mounting_Interface
_VESA = {
    "75": Standard("VESA 75 screen mount", 75.0, "M4", 0.0, 90.0),
    "100": Standard("VESA 100 screen mount", 100.0, "M4", 0.0, 115.0),
}
# Distance between the mounting holes: https://en.wikipedia.org/wiki/Computer_fan. The holes of a
# fan are 4.3 mm wide (https://graphicscardhub.com/pc-fan-screw-size/), so M4 fits. The opening in
# the middle is a little smaller than the frame, which leaves room for the screws.
_FANS = {
    "40": Standard("40 mm fan", 32.0, "M4", 37.0, 40.0),
    "80": Standard("80 mm fan", 71.5, "M4", 76.0, 80.0),
    "92": Standard("92 mm fan", 82.5, "M4", 88.0, 92.0),
    "120": Standard("120 mm fan", 105.0, "M4", 115.0, 120.0),
    "140": Standard("140 mm fan", 124.5, "M4", 135.0, 140.0),
}
# Bore x outside x width. 608: NSK and SKF catalogues. 625: Kinex, miniature bearings. 6000 to 6003:
# https://www.mikipulley.co.jp/en/resources/standards-bearing-mounting-dimensions (excerpt from JIS)
# and https://www.gmn.de. All of them follow the dimension series of ISO 15.
_BEARINGS = {
    "608": Standard("608 ball bearing", diameter=22, length=7, bore=8),
    "625": Standard("625 ball bearing", diameter=16, length=5, bore=5),
    "6000": Standard("6000 ball bearing", diameter=26, length=8, bore=10),
    "6001": Standard("6001 ball bearing", diameter=28, length=8, bore=12),
    "6002": Standard("6002 ball bearing", diameter=32, length=9, bore=15),
    "6003": Standard("6003 ball bearing", diameter=35, length=10, bore=17),
}
# Largest sizes of AA, AAA and CR2032: https://en.wikipedia.org/wiki/List_of_battery_sizes, which
# follows IEC 60086-2. 18650 means 18 x 65.0 mm (https://en.wikipedia.org/wiki/18650_battery), and
# real cells with their sleeve measure up to 18.5 x 65.3 mm (data sheet of the NCR18650B).
_BATTERIES = {
    "aaa": Standard("AAA battery", diameter=10.5, length=44.5),
    "aa": Standard("AA battery", diameter=14.5, length=50.5),
    "18650": Standard("18650 battery", diameter=18.5, length=65.3),
    "cr2032": Standard("CR2032 button cell", diameter=20, length=3.2),
}
# ISO 1222: the screw of a tripod is 1/4-20 UNC, which is 6.35 mm thick.
# https://en.wikipedia.org/wiki/Tripod_(photography). 6.6 mm is the close clearance hole for 1/4
# inch of ASME B18.2.8, and also the medium hole for M6 in ISO 273.
CAMERA = Standard("1/4 inch camera screw", diameter=6.35)
CAMERA_HOLE = 6.6

_FAN_SIZE = "|".join(_FANS)
_BEARING_SIZE = "|".join(_BEARINGS)
_ZZ = r"(?:[- ]?(?:2?rs1?|zz|2?z|2rsh|2rsr))?"
_RULES: list[tuple[str, dict[str, Standard]]] = [
    (r"\bnema[ -]?(14|17|23)\b", _MOTORS),
    (r"\bvesa[ -]?(?:mis-?d[ -]?)?(75|100)\b|\b(75|100) ?(?:x ?(?:75|100) ?)?(?:mm )?vesa\b",
     _VESA),
    (rf"\b({_FAN_SIZE}) ?-?(?:mm|millimeter)?[ -](?:\w+[ -])?(?:fans?|lüfter\w*|ventilator\w*)\b",
     _FANS),
    (rf"\b(?:fans?|lüfter\w*|ventilator\w*)\b[^.\d]{{0,20}}\b({_FAN_SIZE}) ?mm", _FANS),
    (rf"(?<![\w.,])({_BEARING_SIZE}){_ZZ}[ -](?:\w+ )?(?:bearings?|kugellager|rillenkugellager"
     rf"|lager)\b", _BEARINGS),
    (rf"\b(?:bearings?|kugellager|lager|מיסב)\b[^.\d]{{0,15}}\b({_BEARING_SIZE}){_ZZ}\b",
     _BEARINGS),
    (r"(?<![\w.,])(aaa|aa|18650)(?:[- ]?(?:size|cells?|batter\w*|akkus?|zellen?|סוללות|סוללה)\b)",
     _BATTERIES),
    (r"\b(cr ?2032)\b", _BATTERIES),
    (r"\b(18650)s?\b", _BATTERIES),
]  # fmt: skip
_CAMERA = re.compile(
    r"(?:1/4|¼|quarter)[ -]?(?:\"|”|″|inch|in|zoll)?[ -]?(?:20|unc)?.{0,40}"
    r"(?:camera|tripod|kamera|stativ|מצלמה|חצובה)"
    r"|(?:camera|tripod|kamera|stativ|מצלמה|חצובה).{0,60}(?:1/4|¼|quarter)",
    re.IGNORECASE | re.DOTALL,
)


def standards_in(text: str) -> list[Standard]:
    """The standard things that the text names, each one once."""
    found: list[Standard] = []
    for pattern, things in _RULES:
        for match in re.finditer(pattern, text, re.IGNORECASE):
            key = next(group for group in match.groups() if group).lower().replace(" ", "")
            thing = things.get(key)
            if thing and thing not in found:
                found.append(thing)
    if _CAMERA.search(text):
        found.append(CAMERA)
    return found
