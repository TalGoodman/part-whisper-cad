"""A dimensioned drawing of the finished part: one page PDF, paper A4.

`views` finds the lines, `sizes` measures, `place` finds a place for every size, `sheet` puts
everything on the paper and `pdf` writes the file. No other program and no package is needed.

Owner: geometry.
"""

from __future__ import annotations

from datetime import date

from part_whisper.built_part import BuiltPart
from part_whisper.export.drawing.sheet import Sheet, drawing
from part_whisper.geometry.areas import SeparatedPart
from part_whisper.geometry.describe import weight
from part_whisper.geometry.measure import Meter

__all__ = ["drawing_file", "drawing_sheet"]


def drawing_sheet(part: BuiltPart, today: date | None = None) -> tuple[Sheet, bytes]:
    """The layout of the drawing and its PDF file. All sizes come from the finished solid."""
    if isinstance(part, SeparatedPart) and part.whole is not None:
        part = part.whole
    meter = Meter(part)
    return drawing(meter, weight(part, meter.solid.Volume()), today or date.today())


def drawing_file(part: BuiltPart, today: date | None = None) -> bytes:
    """The same part on the same day gives the same bytes."""
    return drawing_sheet(part, today)[1]
