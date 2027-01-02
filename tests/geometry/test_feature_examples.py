"""The example of every feature in docs/features, and the page that shows them."""

from __future__ import annotations

import json
import re
from math import pi
from pathlib import Path
from typing import Any, get_args

import pytest

from part_whisper.geometry import build_part, describe
from part_whisper.geometry.build import BuildError
from part_whisper.recipe.schema import (
    AnyFeature,
    EdgeChoice,
    Hole,
    Outline,
    Profile,
    Recipe,
    Segment,
)
from tests.geometry.draw_features import DRAWN, recipes

DOCS = Path(__file__).parents[2] / "docs"
FILES = sorted((DOCS / "features").glob("*.json"))
NAMES = [file.stem for file in FILES]
PAGE = (DOCS / "FEATURES.md").read_text(encoding="utf-8")

# Calculated by hand from the sizes on the sliders, and not with the code that builds the parts.
CONE = pi * 2.25 / 3 * (4.5**2 + 4.5 * 2.25 + 2.25**2) - pi * 2.25**2 * 2.25
"""What a 9 mm head takes away around a 4.5 mm hole"""
EXPECTED: dict[str, tuple[tuple[float, float, float], float]] = {
    "block": ((60, 40, 20), 60 * 40 * 20),
    "boss": ((60, 40, 11), 60 * 40 * 3 + 4 * pi * (3.5**2 - 1.25**2) * 8),
    "chamfer": ((12, 12, 30), pi * 36 * 28 + pi * 2 / 3 * (36 + 24 + 16)),
    "circular_pattern": ((80, 80, 6), pi * (40**2 - 15**2 - 6 * 3.3**2) * 6),
    "cylinder": ((50, 12, 12), pi * 36 * 50),
    "extrude": ((40, 100, 25), (3 + 25) / 2 * 100 * 40),
    "extrude_arc": ((45, 20, 25), (45 * 25 - pi * 12.5**2 / 2) * 20),
    "extrude_cut": ((40, 60, 30), (40 * 30 - 12 * 12) * 60),
    "fillet": ((60, 40, 6), (60 * 40 - (4 - pi) * 10**2) * 6),
    "fillet_inner": ((40, 40, 40), (40 * 4 + 36 * 4 + (1 - pi / 4) * 8**2) * 40),
    "hole": ((60, 30, 5), (60 * 30 - 2 * pi * 2.25**2) * 5),
    "hole_blind": ((20, 20, 6), pi * 10**2 * 6 - pi * 5.1**2 * 3),
    "hole_counterbored": (
        (60, 25, 12),
        60 * 25 * 12 - 2 * pi * (2.75**2 * 8 + 5.5**2 * 4),
    ),
    "hole_countersunk": ((60, 30, 5), (60 * 30 - 2 * pi * 2.25**2) * 5 - 2 * CONE),
    "hollow_closed": ((40, 40, 30), pi * (20**2 * 30 - 18**2 * 26)),
    "hollow_open": ((80, 50, 30), 80 * 50 * 30 - 76 * 46 * 28),
    "linear_pattern": ((80, 50, 3), (80 * 50 - 8 * (32 * 4 + pi * 2**2)) * 3),
    "linear_pattern_grid": ((80, 56, 4), (80 * 56 - 24 * pi * 3**2) * 4),
    "mirror": ((80, 25, 10), 40 * 25 * 10 + 2 * (20 * 25 - pi * 2.25**2) * 4),
    "pocket": ((80, 50, 15), 80 * 50 * 15 - (74 * 44 - (4 - pi) * 6**2) * 12),
    "profile_l": ((40, 50, 50), (50 * 4 + 46 * 4) * 40),
    "profile_t": ((60, 40, 45), (40 * 4 + 41 * 4) * 60),
    "profile_u": ((30, 80, 20), (30 * 2 + 2 * 18 * 2) * 80),
    "revolve": ((40, 40, 30), pi * (20**2 * 6 + 10**2 * 24 - 4**2 * 30)),
    "revolve_half": ((50, 25, 15), pi / 2 * (25**2 - 20**2) * 15),
    "rib": ((40, 50, 50), (50 * 4 + 46 * 4) * 40 + 36 * 36 / 2 * 4),
    "slot": ((80, 30, 4), (80 * 30 - 34.5 * 5.5 - pi * 2.75**2) * 4),
}


def read(name: str) -> Recipe:
    return Recipe.model_validate_json((DOCS / "features" / f"{name}.json").read_bytes())


def kinds(union: Any) -> tuple[type, ...]:
    return get_args(get_args(union)[0])


@pytest.mark.parametrize("name", NAMES)
def test_an_example_is_one_valid_solid_with_the_expected_measures(name: str) -> None:
    recipe = read(name)
    built = describe(build_part(recipe))
    assert built.ok
    assert not built.problems
    found = built.measurements
    assert found is not None
    assert (found.solid_count, found.valid, found.watertight) == (1, True, True)
    size, volume = EXPECTED[name]
    assert found.size == pytest.approx(size, abs=0.01)
    assert found.volume_mm3 == pytest.approx(volume, rel=1e-4)
    for slider in recipe.parameters:
        if slider.measure is not None:
            assert found.parameters[slider.id] == pytest.approx(slider.value, abs=0.01), slider.id


@pytest.mark.parametrize("name", NAMES)
def test_every_slider_end_gives_a_solid_or_a_clear_message(name: str) -> None:
    start = read(name)
    for slider in start.parameters:
        for value in (slider.min, slider.max):
            recipe = start.model_copy(deep=True)
            recipe.parameter(slider.id).value = value
            try:
                part = build_part(recipe)
            except BuildError:
                continue  # every other error is a crash, and fails the test
            found = describe(part).measurements
            assert found is not None
            assert (found.solid_count, found.valid) == (1, True), (slider.id, value)


def test_every_feature_type_has_an_example() -> None:
    """Fails for a new feature type until it has a file in docs/features."""
    types = {kind.model_fields["type"].default for kind in kinds(AnyFeature)}
    shown = {name: {feature.type for feature in read(name).features} for name in NAMES}
    assert set(EXPECTED) == set(NAMES)
    for type_ in types:
        own = [name for name in NAMES if name == type_ or name.startswith(f"{type_}_")]
        assert own, f"docs/features has no example for {type_}"
        assert all(type_ in shown[name] for name in own), type_


def test_every_important_variant_has_an_example() -> None:
    features = [feature for name in NAMES for feature in read(name).features]
    texts = [json.dumps(feature.model_dump()) for feature in features]

    def has(field: str, value: str) -> bool:
        return any(f'"{field}": "{value}"' in text for text in texts)

    for style in get_args(Hole.model_fields["style"].annotation):
        assert has("style", style), style
    for shape in get_args(Profile.model_fields["shape"].annotation):
        assert has("shape", shape), shape
    for kind in (*kinds(EdgeChoice), *kinds(Segment)):
        assert has("kind", kind.model_fields["kind"].default), kind
    assert has("operation", "cut")
    assert Outline in {type(getattr(feature, "outline", None)) for feature in features}
    opened = {bool(feature.open) for feature in features if feature.type == "hollow"}
    assert opened == {True, False}


def test_the_page_shows_every_example_as_it_is() -> None:
    sections = re.split(r"^### ", PAGE, flags=re.MULTILINE)[1:]
    linked = []
    for section in sections:
        (name,) = re.findall(r"\]\(features/(\w+)\.json\)", section)
        linked.append(name)
        assert f"](features/{name}.webp)" in section
        assert (DOCS / "features" / f"{name}.webp").stat().st_size < 40_000
        (lines,) = re.findall(r"```json\n(.+?)```", section, flags=re.DOTALL)
        features = json.loads((DOCS / "features" / f"{name}.json").read_bytes())["features"]
        for feature in json.loads(f"[{lines}]"):
            assert feature in features, name
    assert sorted(linked) == NAMES
    assert sorted(file.stem for file in (DOCS / "features").glob("*.webp")) == NAMES


def test_every_picture_shows_the_recipe_of_today() -> None:
    """When this fails, draw them again: uv run python -m tests.geometry.draw_features"""
    assert json.loads(DRAWN.read_text(encoding="utf-8")) == recipes()
