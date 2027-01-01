"""What counts as said by the user, in three languages."""

from __future__ import annotations

import pytest

from part_whisper.ai import said
from part_whisper.ai.facts import special_use_in


@pytest.mark.parametrize(
    ("value", "text"),
    [
        (60, "60 mm wide"),
        (80, "8 x 6 cm"),
        (60, "8 x 6 cm"),
        (42.5, "außen 42,5 mm"),
        (25.4, 'a 1" peg'),
        (38.1, "1.5 inches deep"),
        (6.35, "1/4 inch thick"),
        (38.1, "1 1/2 in"),
        (100, 'לוח 100 על 60 מ"מ'),
        (120, 'ברוחב 12 ס"מ'),
        (50, "fünf cm breit"),
    ],
)
def test_sizes_that_were_said(value: float, text: str) -> None:
    assert said.said_length(value, text)


@pytest.mark.parametrize(
    ("value", "text"),
    [(61, "60 mm wide"), (4, "two M4 screws"), (5, "holds my coat"), (600, "60 mm wide")],
)
def test_sizes_that_were_not_said(value: float, text: str) -> None:
    assert not said.said_length(value, text)


@pytest.mark.parametrize(
    ("old", "new", "text"),
    [
        (60, 80, "make it 80 mm wide"),
        (60, 70, "10 mm wider"),
        (60, 50, "1 cm schmaler"),
        (60, 120, "twice as wide"),
        (60, 72, "20 % wider"),
        (60, 30, "half the width"),
    ],
)
def test_changes_that_were_asked_for(old: float, new: float, text: str) -> None:
    assert said.said_change(old, new, text)


def test_a_change_that_was_not_asked_for() -> None:
    assert not said.said_change(60, 90, "add a fillet of 5 mm")


@pytest.mark.parametrize(
    ("text", "use"),
    [
        ("a swing for my son", "holds_people"),
        ("Halter für die Schaukel", "holds_people"),
        ("בסיס לנדנדה", "holds_people"),
        ("phone holder for my car", "vehicle"),
        ("Halterung am Fahrrad", "vehicle"),
        ("a bolt-on carabiner anchor", "climbing"),
        ("mount for the compressed air tank", "pressure"),
        ("an eye for the hoist", "lifting"),
        ("bracket for a wheelchair", "medical"),
        ("wheel for a toy car", None),
        ("a card holder", None),
        ("shelf for my guitar", None),
    ],
)
def test_words_of_special_uses(text: str, use: str | None) -> None:
    assert special_use_in(text) == use
