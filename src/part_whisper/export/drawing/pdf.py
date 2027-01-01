"""A small writer for PDF files of one page: lines, curves, filled shapes and text.

It writes only what the drawing needs, with the two standard fonts Helvetica and Helvetica Bold.
Every PDF reader has them or a font with the same widths, so no font is in the file. Lengths are in
millimeters, and the lower left corner of the page is the origin.

Nothing about the time, the computer or the user is in the file. The same page gives the same bytes.

Owner: geometry.
"""

from __future__ import annotations

import unicodedata
import zlib
from collections.abc import Iterator, Sequence
from contextlib import contextmanager
from typing import Literal

MM = 72 / 25.4
"""Points of a PDF file in one millimeter"""
CAPITALS = 0.718
"""Height of a capital letter or a digit, as a share of the size of the font"""
BELOW = 0.21
"""How far letters such as g go below the line, as a share of the size of the font"""

Point = tuple[float, float]
Align = Literal["left", "middle", "right"]

_WIDTHS = {
    False: """
278 278 355 556 556 889 667 191 333 333 389 584 278 333 278 278 556 556 556 556 556 556 556 556 556
556 278 278 584 584 584 556 1015 667 667 722 722 667 611 778 722 278 500 667 556 833 722 778 667 778
722 667 611 722 667 944 667 667 611 278 278 278 469 556 333 556 556 500 556 556 278 556 556 222 222
500 222 833 556 556 556 556 333 500 278 556 500 722 500 500 500 334 260 334 584 350 556 350 222 556
333 1000 556 556 333 1000 667 333 1000 350 611 350 350 222 222 333 333 350 556 1000 333 1000 500 333
944 350 500 667 278 333 556 556 556 556 260 556 333 737 370 556 584 333 737 333 400 584 333 333 333
556 537 278 333 333 365 556 834 834 834 611 667 667 667 667 667 667 1000 722 667 667 667 667 278 278
278 278 722 722 778 778 778 778 778 584 778 722 722 722 722 667 667 611 556 556 556 556 556 556 889
500 556 556 556 556 278 278 278 278 556 556 556 556 556 556 556 584 611 556 556 556 556 500 556 500
""",
    True: """
278 333 474 556 556 889 722 238 333 333 389 584 278 333 278 278 556 556 556 556 556 556 556 556 556
556 333 333 584 584 584 611 975 722 722 722 722 667 611 778 722 278 556 722 611 833 722 778 667 778
722 667 611 722 667 944 667 667 611 333 278 333 584 556 333 556 611 556 611 556 333 611 611 278 278
556 278 889 611 611 611 611 389 556 333 611 556 778 556 556 500 389 280 389 584 350 556 350 278 556
500 1000 556 556 333 1000 667 333 1000 350 611 350 350 278 278 500 500 350 556 1000 333 1000 556 333
944 350 500 667 278 333 556 556 556 556 280 556 333 737 370 556 584 333 737 333 400 584 333 333 333
611 556 278 333 333 365 556 834 834 834 611 722 722 722 722 722 722 1000 722 667 667 667 667 278 278
278 278 722 722 778 778 778 778 778 584 778 722 722 722 722 667 667 611 556 556 556 556 556 556 889
556 556 556 556 556 278 278 278 278 611 611 611 611 611 611 611 584 611 611 611 611 611 556 611 556
""",
}
"""Width of every letter from number 32 on, in thousandths of the size, from the metrics that Adobe
published for the standard fonts of PDF"""
_WIDTH = {bold: [int(width) for width in text.split()] for bold, text in _WIDTHS.items()}

_LIKE = str.maketrans("ŁłĐđĦħıŦŧ⌀∅−‐‑‒″′", "LlDdHhiTtØØ----\"'") | str.maketrans(
    {"≤": "<=", "≥": ">=", "→": "->", "ẞ": "SS"}
)
"""Letters that the standard fonts lack, and what can stand for them without changing the meaning"""


def plain(text: str) -> tuple[str, bool]:
    """Text with the letters that the standard fonts have, and whether nothing got lost.

    Accents that are missing are left out ("ś" becomes "s"), and so are small pictures. When letters
    of another alphabet are missing, the second value is False, and the text must not be shown.
    """
    shown, complete = [], True
    for letter in unicodedata.normalize("NFC", text).translate(_LIKE):
        if _has(letter):
            shown.append(letter)
            continue
        base = "".join(
            c for c in unicodedata.normalize("NFKD", letter) if not unicodedata.combining(c)
        ).translate(_LIKE)
        if base and all(map(_has, base)):
            shown.append(base)
        elif unicodedata.category(letter)[0] in "LNPS" and unicodedata.category(letter) != "So":
            complete = False
    return " ".join("".join(shown).split()), complete


def _has(letter: str) -> bool:
    try:
        return letter.encode("cp1252")[0] >= 32
    except UnicodeEncodeError:
        return False


def text_width(text: str, size: float, bold: bool = False) -> float:
    """Width of a text that `plain` returned, in the unit of `size`."""
    return sum(_WIDTH[bold][code - 32] for code in text.encode("cp1252")) * size / 1000


def shortened(text: str, size: float, width: float, bold: bool = False) -> str:
    """The text, or its beginning with three dots when it is wider than `width`."""
    if text_width(text, size, bold) <= width:
        return text
    while text and text_width(f"{text}...", size, bold) > width:
        text = text[:-1].rstrip()
    return f"{text}..."


def wrapped(text: str, size: float, width: float, lines: int, bold: bool = False) -> list[str]:
    """The text in at most `lines` lines. What does not fit ends with three dots."""
    found: list[str] = []
    words = text.split()
    while words and len(found) < lines - 1:
        line = words[0]
        if text_width(line, size, bold) > width:  # one endless word
            kept = len(line)
            while text_width(line[:kept], size, bold) > width:
                kept -= 1
            line, words[0] = line[:kept], line[kept:]
        else:
            words.pop(0)
            while words and text_width(f"{line} {words[0]}", size, bold) <= width:
                line = f"{line} {words.pop(0)}"
        found.append(line)
    if words:
        found.append(shortened(" ".join(words), size, width, bold))
    return found


class Page:
    def __init__(self, width: float, height: float) -> None:
        self.width, self.height = width, height
        self._parts: list[str] = [f"{MM:.6f} 0 0 {MM:.6f} 0 0 cm 0 J 1 j"]
        self._pen: tuple[object, ...] = ()
        self._ink = 0.0

    @contextmanager
    def named(self, name: str) -> Iterator[None]:
        """Mark what is drawn inside, so that the parts of the sheet can be told apart."""
        self._parts.append(f"/{name} BMC")
        yield
        self._parts.append("EMC")

    def pen(self, width: float, dash: Sequence[float] = (), gray: float = 0.0) -> None:
        """How the next lines look: their width, and the lengths of dashes and gaps in turn."""
        wanted = (width, tuple(dash), gray)
        if wanted != self._pen:
            self._pen = wanted
            dashes = " ".join(map(_number, dash))
            self._parts.append(f"{_number(width)} w [{dashes}] 0 d {_number(gray)} G")

    def _fill_with(self, gray: float) -> None:
        if gray != self._ink:
            self._ink = gray
            self._parts.append(f"{_number(gray)} g")

    def line(self, *points: Point) -> None:
        """Straight lines from point to point."""
        self._parts.append(_path(points) + " S")

    def curve(self, points: Sequence[Point]) -> None:
        """Smooth curves: a start, then two control points and an end for every piece."""
        pieces = [f"{_at(points[0])} m"]
        for number in range(1, len(points), 3):
            pieces.append(" ".join(map(_at, points[number : number + 3])) + " c")
        self._parts.append(" ".join(pieces) + " S")

    def circle(self, middle: Point, radius: float) -> None:
        x, y = middle
        k = 0.5522848
        quarters = [(1, 0), (1, k), (k, 1), (0, 1), (-k, 1), (-1, k), (-1, 0), (-1, -k), (-k, -1)]
        quarters += [(0, -1), (k, -1), (1, -k), (1, 0)]
        self.curve([(x + a * radius, y + b * radius) for a, b in quarters])

    def filled(self, *points: Point, gray: float = 0.0) -> None:
        self._fill_with(gray)
        self._parts.append(_path(points) + " f")

    def box(self, x: float, y: float, width: float, height: float) -> None:
        self._parts.append(f"{_at((x, y))} {_number(width)} {_number(height)} re S")

    def text(
        self,
        x: float,
        y: float,
        text: str,
        size: float,
        *,
        bold: bool = False,
        align: Align = "left",
        direction: Point = (1.0, 0.0),
        gray: float = 0.0,
    ) -> None:
        """Write one line. `x` and `y` are on the line on which the letters stand."""
        if not text:
            return
        cos, sin = direction
        share = {"left": 0.0, "middle": 0.5, "right": 1.0}[align]
        back = text_width(text, size, bold) * share
        place = f"{_number(cos)} {_number(sin)} {_number(-sin)} {_number(cos)}"
        self._fill_with(gray)
        self._parts.append(
            f"BT /{'B' if bold else 'R'} {_number(size)} Tf {place} "
            f"{_at((x - cos * back, y - sin * back))} Tm {_string(text)} Tj ET"
        )

    def file(self, title: str) -> bytes:
        """The whole PDF file. The title may hold the letters of every language."""
        content = zlib.compress("\n".join(self._parts).encode("ascii"), 9)
        font = "<< /Type /Font /Subtype /Type1 /BaseFont /{} /Encoding /WinAnsiEncoding >>"
        objects = [
            b"<< /Type /Catalog /Pages 2 0 R /Lang (en) "
            b"/ViewerPreferences << /DisplayDocTitle true /PrintScaling /None >> >>",
            b"<< /Type /Pages /Kids [3 0 R] /Count 1 >>",
            f"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 {_number(self.width * MM)} "
            f"{_number(self.height * MM)}] /Contents 4 0 R "
            "/Resources << /Font << /R 5 0 R /B 6 0 R >> >> >>".encode(),
            f"<< /Length {len(content)} /Filter /FlateDecode >>\nstream\n".encode()
            + content
            + b"\nendstream",
            font.format("Helvetica").encode(),
            font.format("Helvetica-Bold").encode(),
            b"<< /Title <FEFF" + title.encode("utf-16-be", "replace").hex().upper().encode() + b"> "
            b"/Creator (PartWhisper) >>",
        ]
        data = bytearray(b"%PDF-1.7\n%\xe2\xe3\xcf\xd3\n")
        places = []
        for number, body in enumerate(objects, 1):
            places.append(len(data))
            data += f"{number} 0 obj\n".encode() + body + b"\nendobj\n"
        table = len(data)
        data += f"xref\n0 {len(objects) + 1}\n0000000000 65535 f \n".encode()
        data += b"".join(f"{place:010d} 00000 n \n".encode() for place in places)
        data += (
            f"trailer\n<< /Size {len(objects) + 1} /Root 1 0 R /Info {len(objects)} 0 R >>\n"
            f"startxref\n{table}\n%%EOF\n"
        ).encode()
        return bytes(data)


def _number(value: float) -> str:
    text = f"{value:.3f}".rstrip("0").rstrip(".")
    return "0" if text in {"", "-0"} else text


def _at(point: Point) -> str:
    return f"{_number(point[0])} {_number(point[1])}"


def _path(points: Sequence[Point]) -> str:
    first, *others = points
    return " ".join([f"{_at(first)} m", *(f"{_at(point)} l" for point in others)])


def _string(text: str) -> str:
    """A text in round brackets. Nothing in it can end the text or start a command."""
    shown = []
    for code in text.encode("cp1252"):
        if code in b"()\\" or not 32 <= code < 127:
            shown.append(f"\\{code:03o}")
        else:
            shown.append(chr(code))
    return f"({''.join(shown)})"
