"""Only the strength check may say something about strength."""

from __future__ import annotations

import pytest

from part_whisper.ai.wording import for_user, without_claims


@pytest.mark.parametrize(
    ("written", "shown"),
    [
        ("A flat plate with four holes.", "A flat plate with four holes."),
        ("A robust wall hook with a thick base.", "A wall hook with a thick base."),
        (
            "An L-shaped steel bracket, designed to withstand a 200 N downward load.",
            "An L-shaped steel bracket.",
        ),
        (
            "A compact L-shaped shelf 120 mm wide with a stiffening rib to support 2 kg.",
            "A compact L-shaped shelf 120 mm wide with a stiffening rib.",
        ),
        (
            "The load is now 12 kg, and the corners are rounded for better stress distribution.",
            "The load is now 12 kg, and the corners are rounded.",
        ),
        ("The arm thickness is sufficient to carry 3 kg without bending.", ""),
        (
            "This part is safe. The shaft runs from front to back.",
            "The shaft runs from front to back.",
        ),
    ],
)
def test_claims_about_strength_are_cut(written: str, shown: str) -> None:
    assert without_claims(written) == shown


def test_problems_in_words_for_the_user() -> None:
    technical = "screw_holes: position [0, -32] with its size of 4.5 x 4.5 does not fit on base.top"
    assert for_user(technical) == "“screw holes” does not fit into its place"
    assert "unknown" not in for_user("body: unknown parameter arm_thickness")
