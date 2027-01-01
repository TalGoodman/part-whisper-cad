"""The finished part as a file: 3MF, STEP, STL, a PDF drawing or a CadQuery script.

Owner: geometry.
"""

from __future__ import annotations

from typing import Literal

from part_whisper.built_part import BuiltPart
from part_whisper.contracts import PrintResult
from part_whisper.export.drawing import drawing_file
from part_whisper.export.files import step_file, stl_file
from part_whisper.export.script import script_file
from part_whisper.export.threemf import ExportError, threemf_file

__all__ = ["ExportError", "export_part"]


def export_part(
    part: BuiltPart,
    kind: Literal["step", "stl", "3mf", "pdf", "script"],
    printing: PrintResult | None = None,
) -> bytes:
    """The content of the file that the user downloads.

    Only 3MF needs the finished print check of this part. Without it, it raises ExportError, and so
    does a drawing that can't be made.
    """
    if kind == "step":
        return step_file(part)
    if kind == "stl":
        return stl_file(part)
    if kind == "3mf":
        return threemf_file(part, printing)
    if kind == "pdf":
        return drawing_file(part)
    if kind == "script":
        return script_file(part)
    raise ValueError(f"unknown kind of file: {kind}")
