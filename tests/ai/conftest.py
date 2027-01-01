"""The AI tests never see a real key."""

import pytest


@pytest.fixture(autouse=True)
def _no_keys(monkeypatch: pytest.MonkeyPatch) -> None:
    for name in ("ANTHROPIC_API_KEY", "OPENAI_API_KEY", "PART_WHISPER_OPENAI_COMPATIBLE_KEY"):
        monkeypatch.delenv(name, raising=False)
