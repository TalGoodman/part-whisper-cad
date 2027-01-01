from __future__ import annotations

import sys
from types import ModuleType

import pytest

from tests.checks import parts


@pytest.fixture(autouse=True)
def geometry(monkeypatch: pytest.MonkeyPatch) -> ModuleType:
    """A small stand-in for the geometry code, so that these tests only test the checks."""
    stand_in = ModuleType("part_whisper.geometry")
    stand_in.triangulate = parts.triangulate  # type: ignore[attr-defined]
    monkeypatch.setitem(sys.modules, "part_whisper.geometry", stand_in)
    return stand_in
