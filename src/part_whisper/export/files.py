"""STEP and STL files.

Owner: geometry.
"""

# OCP comes without type information, so its names can't be checked.
# pyright: reportAttributeAccessIssue=false

from __future__ import annotations

import re
import struct
import tempfile
import unicodedata
from pathlib import Path

import numpy as np
from OCP.APIHeaderSection import APIHeaderSection_MakeHeader
from OCP.IFSelect import IFSelect_ReturnStatus
from OCP.Interface import Interface_Static
from OCP.STEPControl import STEPControl_StepModelType, STEPControl_Writer
from OCP.TCollection import TCollection_HAsciiString

from part_whisper.built_part import BuiltPart
from part_whisper.geometry.mesh import triangulate

STL_TOLERANCE = 0.02
"""Largest distance between an STL triangle and the real surface in mm"""
STL_ANGLE = 0.1
"""Largest angle between two STL triangles of a round face, in radians"""
_TRIANGLE = np.dtype([("normal", "<f4", (3,)), ("corners", "<f4", (3, 3)), ("attribute", "<u2")])


def one_line(text: str) -> str:
    """Text of the user as one line. Nothing in it can end the line or hide text."""
    clean = "".join(" " if unicodedata.category(c)[0] in "CZ" else c for c in text)
    return " ".join(clean.split())


def plain_name(name: str) -> str:
    """The name of the part with letters that every CAD program can read."""
    text = unicodedata.normalize("NFKD", name).encode("ascii", "ignore").decode("ascii")
    return re.sub(r"[^A-Za-z0-9]+", "_", text).strip("_")[:60] or "part"


def step_file(part: BuiltPart) -> bytes:
    """The exact solid, in millimeters. The product carries the name of the part."""
    name = plain_name(part.recipe.name)
    writer = STEPControl_Writer()
    Interface_Static.SetCVal_s("write.step.product.name", name)
    Interface_Static.SetCVal_s("write.step.unit", "MM")
    writer.Transfer(part.solid.wrapped, STEPControl_StepModelType.STEPControl_AsIs)
    header = APIHeaderSection_MakeHeader(writer.Model())
    header.SetName(TCollection_HAsciiString(name))
    header.SetAuthorValue(1, TCollection_HAsciiString(""))
    header.SetOrganizationValue(1, TCollection_HAsciiString(""))
    header.SetOriginatingSystem(TCollection_HAsciiString("PartWhisper"))
    with tempfile.TemporaryDirectory(prefix="part_whisper_") as folder:
        path = Path(folder) / "part.step"
        if writer.Write(str(path)) != IFSelect_ReturnStatus.IFSelect_RetDone:
            raise OSError("the STEP file could not be written")
        data = path.read_bytes()
    # The writer adds a running number to the name. Without it, the same part gives the same file.
    return re.sub(rf"'{name} \d+'".encode(), f"'{name}'".encode(), data)


def stl_file(part: BuiltPart) -> bytes:
    """A closed triangle mesh in the binary STL format."""
    mesh = triangulate(part, STL_TOLERANCE, STL_ANGLE, divided=False)
    corners = mesh.vertices[mesh.triangles]
    normals = np.cross(corners[:, 1] - corners[:, 0], corners[:, 2] - corners[:, 0])
    lengths = np.linalg.norm(normals, axis=1, keepdims=True)
    data = np.zeros(len(corners), dtype=_TRIANGLE)
    data["normal"] = normals / np.maximum(lengths, 1e-12)
    data["corners"] = corners
    header = b"PartWhisper, lengths in millimeters".ljust(80)
    return header + struct.pack("<I", len(data)) + data.tobytes()
