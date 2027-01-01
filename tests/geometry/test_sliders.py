"""Every slider of every example in random positions: a valid part, or a clear message."""

import random

import pytest

from part_whisper.geometry import BuildError, build_part, describe
from part_whisper.geometry.build import TrackedPart
from tests.geometry.parts import EXAMPLE_NAMES, example

BLOCKS = 4
RUNS = 50
"""Settings per block. Four blocks give 200 settings per example."""


@pytest.mark.slow
@pytest.mark.parametrize("block", range(BLOCKS))
@pytest.mark.parametrize("name", EXAMPLE_NAMES)
def test_random_slider_settings(name: str, block: int) -> None:
    chance = random.Random(f"{name} {block}")  # noqa: S311 - always the same settings
    sliders = example(name).parameters
    built = 0
    messages: list[str] = []
    for _ in range(RUNS):
        values = {}
        for slider in sliders:
            steps = round((slider.max - slider.min) / slider.step)
            value = slider.min + chance.randint(0, steps) * slider.step
            values[slider.id] = round(min(value, slider.max), 6)
        recipe = example(name, **values)
        try:
            part = build_part(recipe)
        except BuildError as error:
            messages.append(error.problem.message)
            continue
        built += 1
        assert isinstance(part, TrackedPart)
        result = describe(part)
        now = result.measurements
        assert now is not None
        assert now.valid, values
        assert now.watertight, values
        assert now.solid_count == 1, values
        assert now.volume_mm3 > 0, values
        # A slider and the finished part agree, or the user is told.
        told = {problem.parameter for problem in result.problems}
        for slider in recipe.parameters:
            if slider.measure is not None and slider.id not in told:
                assert now.parameters[slider.id] == pytest.approx(slider.value, abs=0.011), (
                    slider.id,
                    values,
                )
    assert all(message.endswith(".") for message in messages)
    assert built >= RUNS * 0.9, messages


@pytest.mark.speed
def test_the_bracket_is_fast_enough_for_a_slider() -> None:
    """The whole way has to take less than 0.5 seconds. Most of it happens here."""
    import time

    times = []
    for width in range(60, 70):
        start = time.perf_counter()
        describe(build_part(example("wall_bracket", width=width)))
        times.append(time.perf_counter() - start)
    assert sorted(times)[5] < 0.4, times
