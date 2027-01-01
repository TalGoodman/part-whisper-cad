"""The finished part as a file: STEP, STL or a CadQuery script.

Owner: geometry.
"""

from __future__ import annotations

from typing import Literal

from part_whisper.built_part import BuiltPart
from part_whisper.export.files import step_file, stl_file
from part_whisper.export.script import script_file

__all__ = ["export_part"]


def export_part(part: BuiltPart, kind: Literal["step", "stl", "script"]) -> bytes:
    """The content of the file that the user downloads."""
    if kind == "step":
        return step_file(part)
    if kind == "stl":
        return stl_file(part)
    if kind == "script":
        return script_file(part)
    raise ValueError(f"unknown kind of file: {kind}")
