"""Typical values of the five materials. Every number has its source in docs/ENGINEERING.md.

Where good sources disagree, the more careful value is used: the lowest strength, the lowest
stiffness and the highest density.

Owner: engineering-checks.
"""

from __future__ import annotations

from dataclasses import dataclass

from part_whisper.recipe.schema import Material

GRAVITY = 9.81
"""m/s2, as in section 5.2 of the build prompt"""


@dataclass(frozen=True, slots=True)
class MaterialData:
    label: str
    printed: bool
    density: float
    """g/cm3"""
    stiffness: float
    """Young's modulus in MPa"""
    poisson: float
    strength: float
    """MPa. Plastic: along the layers. Metal: yield strength."""
    layer_strength: float | None = None
    """MPa, for a pull that separates the printed layers"""
    softens_at: float | None = None
    """Degrees Celsius at which it bends under load (heat deflection temperature, 0.45 MPa)"""
    thick: tuple[tuple[float, float], ...] = ()
    """Lower strength of thick material: (above this thickness in mm, MPa)"""
    note: str | None = None

    def strength_for(self, thickness: float) -> float:
        strength = self.strength
        for above, lower in self.thick:
            if thickness > above:
                strength = lower
        return strength


MATERIALS: dict[Material, MaterialData] = {
    "PLA": MaterialData(
        label="PLA",
        printed=True,
        density=1.24,
        stiffness=2160,
        poisson=0.35,
        strength=39,
        layer_strength=17,
        softens_at=55,
    ),
    "PETG": MaterialData(
        label="PETG",
        printed=True,
        density=1.28,
        stiffness=1120,
        poisson=0.37,
        strength=34,
        layer_strength=18,
        softens_at=68,
    ),
    "ABS": MaterialData(
        label="ABS",
        printed=True,
        density=1.10,
        stiffness=1699,
        poisson=0.36,
        strength=29,
        layer_strength=19,
        softens_at=86,
    ),
    "AL6061": MaterialData(
        label="aluminum 6061",
        printed=False,
        density=2.70,
        stiffness=68900,
        poisson=0.33,
        strength=240,
        note="The values are for aluminum 6061 in the common temper T6. Softer tempers are much "
        "weaker, so ask for T6 when you buy it.",
    ),
    "S235": MaterialData(
        label="S235 steel",
        printed=False,
        density=7.85,
        stiffness=210000,
        poisson=0.30,
        strength=235,
        thick=((16, 225), (40, 215)),
    ),
}


def weight_g(volume_mm3: float, material: Material) -> float:
    """Weight in grams of a part that is solid inside (printed with 100% infill)."""
    return volume_mm3 / 1000 * MATERIALS[material].density
