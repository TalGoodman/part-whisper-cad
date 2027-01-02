"""A 3MF file for the slicer: the part as it should be printed, with the settings the checks assume.

The file follows the 3MF core specification 1.4. The part is turned into the print direction of the
print check and stands on the print bed.

The strength check assumes a part that is solid inside (docs/ENGINEERING.md, section 2) and no
special layer height or number of walls. So the only print setting in the file is the infill, 100 %:

- PrusaSlicer reads it from `Metadata/Slic3r_PE_model.config`.
- Cura reads it from the `cura:` entry of the object.
- OrcaSlicer and Bambu Studio only read `Metadata/model_settings.config`. It is left out on purpose:
  Bambu Studio takes every file that has it for a project of its own, and saves over it.

The material, the direction and the supports are in the file as text. Temperatures, speeds and
anything else about the printer are never written.

Owner: geometry.
"""

from __future__ import annotations

import io
import zipfile
from html import escape

import numpy as np
from numpy.typing import NDArray

from part_whisper.built_part import BuiltPart
from part_whisper.contracts import PrintDirection, PrintResult, Problem
from part_whisper.export.files import STL_ANGLE, STL_TOLERANCE, one_line
from part_whisper.geometry.mesh import triangulate
from part_whisper.recipe.schema import Recipe

INFILL = 100
"""Percent. The strength and the weight are calculated for a part that is solid inside."""
CORE = "http://schemas.microsoft.com/3dmanufacturing/core/2015/02"
CURA = "http://software.ultimaker.com/xml/cura/3mf/2015/10"
OWN = "https://github.com/TalGoodman/part-whisper-cad/3mf/2027/01"

_XML = '<?xml version="1.0" encoding="UTF-8"?>\n'
_CONTENT_TYPES = f"""{_XML}\
<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">
 <Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>
 <Default Extension="model" ContentType="application/vnd.ms-package.3dmanufacturing-3dmodel+xml"/>
 <Default Extension="config" ContentType="application/xml"/>
</Types>
"""
_RELATIONSHIPS = f"""{_XML}\
<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">
 <Relationship Target="/3D/3dmodel.model" Id="rel-1" \
Type="http://schemas.microsoft.com/3dmanufacturing/2013/01/3dmodel"/>
</Relationships>
"""


class ExportError(Exception):
    """There is no such file for this part. The message is written for the user."""

    def __init__(self, message: str, code: str = "no_print_direction") -> None:
        super().__init__(message)
        self.problem = Problem(level="error", code=code, message=message)


def threemf_file(part: BuiltPart, printing: PrintResult | None) -> bytes:
    """`printing` is the finished print check of exactly this part. Raises ExportError."""
    direction = _direction(part, printing)
    mesh = triangulate(part, STL_TOLERANCE, STL_ANGLE, divided=False)
    points = _as_printed(mesh.vertices, np.array(direction.up))
    name = one_line(part.recipe.name) or "Part"
    return _packed(
        {
            "[Content_Types].xml": _CONTENT_TYPES,
            "_rels/.rels": _RELATIONSHIPS,
            "3D/3dmodel.model": _model(name, part.recipe, direction, points, mesh.triangles),
            "Metadata/Slic3r_PE_model.config": _prusa_settings(name, len(mesh.triangles)),
        }
    )


def _direction(part: BuiltPart, printing: PrintResult | None) -> PrintDirection:
    """The direction for which strength and supports were checked. It is never guessed."""
    if printing is None or printing.recipe_hash != part.recipe_hash:
        raise ExportError(
            "The print check for this part is not finished yet. A 3MF file needs it, because it "
            "holds the part the way it should be printed."
        )
    if printing.status == "not_printed":
        raise ExportError(
            "This part is made of metal and is not printed, so there is no 3MF file for it. "
            "Use STEP for a workshop."
        )
    for direction in printing.directions:
        if direction.id == printing.chosen:
            return direction
    raise ExportError(
        "The print check found no print direction for this part, so there is no 3MF file. "
        "Use STL, and turn the part in your slicer."
    )


def _as_printed(points: NDArray[np.float64], up: NDArray[np.float64]) -> NDArray[np.float64]:
    """Turn the part so that `up` points up, and put it on the front left corner of the bed.

    The specification wants all coordinates to be positive. Slicers move the part to the middle.
    """
    if up[0]:
        back = np.array([0.0, 1.0, 0.0])
        right = np.cross(back, up)
    else:
        right = np.array([1.0, 0.0, 0.0])
        back = np.cross(up, right)
    turned = points @ np.array([right, back, up]).T
    return turned - turned.min(axis=0)


def _number(value: float) -> str:
    """Finer than the distance at which two corners count as one, so that none fall together."""
    return f"{value:.5f}".rstrip("0").rstrip(".")


def _model(
    name: str,
    recipe: Recipe,
    direction: PrintDirection,
    points: NDArray[np.float64],
    triangles: NDArray[np.int64],
) -> str:
    material = recipe.requirements.material
    supports = "needed" if direction.needs_supports else "not needed"
    notes = {
        "Title": name,
        "Application": "PartWhisper",
        "Description": f"The part lies here as it should be printed: {direction.label}. "
        f"Print it with {material} and {INFILL}% infill. Supports are {supports}.",
        "partwhisper:Material": material,
        "partwhisper:Infill": f"{INFILL}%",
        "partwhisper:PrintDirection": direction.label,
        "partwhisper:Supports": supports,
    }
    lines = [
        f'{_XML}<model unit="millimeter" xml:lang="en-US" xmlns="{CORE}" xmlns:cura="{CURA}" '
        f'xmlns:partwhisper="{OWN}">',
        *(f' <metadata name="{key}">{escape(text)}</metadata>' for key, text in notes.items()),
        " <resources>",
        f'  <object id="1" name="{escape(name)}" type="model">',
        "   <metadatagroup>",
        f'    <metadata name="cura:infill_sparse_density">{INFILL}</metadata>',
        "   </metadatagroup>",
        "   <mesh>",
        "    <vertices>",
        *(
            f'     <vertex x="{_number(x)}" y="{_number(y)}" z="{_number(z)}"/>'
            for x, y, z in points.tolist()
        ),
        "    </vertices>",
        "    <triangles>",
        *(f'     <triangle v1="{a}" v2="{b}" v3="{c}"/>' for a, b, c in triangles.tolist()),
        "    </triangles>",
        "   </mesh>",
        "  </object>",
        " </resources>",
        ' <build>\n  <item objectid="1"/>\n </build>',
        "</model>\n",
    ]
    return "\n".join(lines)


def _prusa_settings(name: str, triangles: int) -> str:
    """Settings of one object, as PrusaSlicer writes them itself.

    Its usual patterns for the inside can't fill a part completely, so straight lines are chosen.
    """
    settings = {"name": name, "fill_density": f"{INFILL}%", "fill_pattern": "rectilinear"}
    lines = [
        f'  <metadata type="object" key="{key}" value="{escape(value)}"/>\n'
        for key, value in settings.items()
    ]
    return (
        f'{_XML}<config>\n <object id="1" instances_count="1">\n{"".join(lines)}'
        f'  <volume firstid="0" lastid="{triangles - 1}">\n'
        f'   <metadata type="volume" key="name" value="{escape(name)}"/>\n'
        '   <metadata type="volume" key="volume_type" value="ModelPart"/>\n'
        "  </volume>\n </object>\n</config>\n"
    )


def _packed(files: dict[str, str]) -> bytes:
    """A zip archive without the time and the computer, so the same part gives the same bytes."""
    data = io.BytesIO()
    with zipfile.ZipFile(data, "w") as archive:
        for path, text in files.items():
            entry = zipfile.ZipInfo(path, date_time=(1980, 1, 1, 0, 0, 0))
            entry.compress_type = zipfile.ZIP_DEFLATED
            entry.create_system = 0
            entry.external_attr = 0
            archive.writestr(entry, text.encode("utf-8"))
    return data.getvalue()
