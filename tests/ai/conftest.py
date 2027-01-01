"""The AI tests never see a real key."""

from typing import Any

import pytest

from part_whisper.ai.service import _Service


@pytest.fixture(autouse=True)
def _no_keys(monkeypatch: pytest.MonkeyPatch) -> None:
    for name in ("ANTHROPIC_API_KEY", "OPENAI_API_KEY", "PART_WHISPER_OPENAI_COMPATIBLE_KEY"):
        monkeypatch.delenv(name, raising=False)


@pytest.fixture
def features_by_the_ai(monkeypatch: pytest.MonkeyPatch) -> None:
    """For tests of the second way, which follows when no plan of pieces has worked: the AI writes
    the features itself. test_by_pieces.py tests the first way and the change between them."""

    async def no_plan(*_: Any) -> None:
        return None

    monkeypatch.setattr(_Service, "from_pieces", no_plan)
