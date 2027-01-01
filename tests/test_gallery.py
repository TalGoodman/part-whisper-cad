"""The gallery shows the example parts as they are now."""

from __future__ import annotations

import json
import struct
from pathlib import Path

import pytest

from part_whisper.geometry import build_part, describe
from part_whisper.server.store import load_examples

GALLERY = Path(__file__).resolve().parents[1] / "docs" / "gallery"
PARTS = {
    entry["id"]: entry
    for entry in json.loads((GALLERY / "parts.json").read_text(encoding="utf-8"))["parts"]
}


def outer_size(stl: bytes) -> list[float]:
    (count,) = struct.unpack_from("<I", stl, 80)
    assert len(stl) == 84 + 50 * count
    corners = [
        struct.unpack_from("<3f", stl, 84 + 50 * number + 12 * corner)
        for number in range(count)
        for corner in (1, 2, 3)
    ]
    return [max(axis) - min(axis) for axis in zip(*corners, strict=True)]


def test_every_example_is_in_the_gallery() -> None:
    assert list(PARTS) == list(load_examples())


@pytest.mark.parametrize("name", list(PARTS))
def test_the_file_shows_the_part_as_it_is_built_now(name: str) -> None:
    stl = (GALLERY / PARTS[name]["stl"]).read_bytes()
    assert len(stl) < 2_000_000
    made = describe(build_part(load_examples()[name].recipe))
    assert made.measurements is not None
    assert outer_size(stl) == pytest.approx(list(made.measurements.size), abs=0.05)
    assert PARTS[name]["weight_g"] == pytest.approx(made.weight_g, abs=0.06)
