"""Settings on this computer and the example parts. Keys are stored elsewhere, see ai.keys."""

from __future__ import annotations

import json
import logging
import os
import sys
import tempfile
from functools import lru_cache
from importlib import resources
from pathlib import Path

from pydantic import ValidationError

from part_whisper.server.models import AppSettings, Example

log = logging.getLogger(__name__)


def data_folder() -> Path:
    """Where this program keeps its settings. PART_WHISPER_HOME overrides it."""
    chosen = os.environ.get("PART_WHISPER_HOME")
    if chosen:
        return Path(chosen)
    if sys.platform == "win32":
        base = Path(os.environ.get("APPDATA") or Path.home() / "AppData" / "Roaming")
        return base / "PartWhisper"
    if sys.platform == "darwin":
        return Path.home() / "Library" / "Application Support" / "PartWhisper"
    base = Path(os.environ.get("XDG_CONFIG_HOME") or Path.home() / ".config")
    return base / "part-whisper"


class SettingsStore:
    def __init__(self, folder: Path | None = None) -> None:
        self.path = (folder or data_folder()) / "settings.json"

    def load(self) -> AppSettings:
        try:
            return AppSettings.model_validate_json(self.path.read_bytes())
        except FileNotFoundError:
            return AppSettings()
        except (OSError, ValidationError, ValueError):
            log.warning("The settings file can't be read. The default settings are used.")
            return AppSettings()

    def save(self, settings: AppSettings) -> None:
        """Write to a temporary file first, so a crash can't leave half a file."""
        self.path.parent.mkdir(parents=True, exist_ok=True)
        handle, name = tempfile.mkstemp(dir=self.path.parent, suffix=".tmp")
        try:
            with os.fdopen(handle, "w", encoding="utf-8") as file:
                file.write(settings.model_dump_json(indent=2))
            Path(name).replace(self.path)
        except OSError:
            Path(name).unlink(missing_ok=True)
            raise


@lru_cache(maxsize=1)
def load_examples() -> dict[str, Example]:
    """All example parts by id, in alphabetical order, the wall bracket first."""
    from part_whisper.ai import recorded_steps

    found: dict[str, Example] = {}
    folder = resources.files("part_whisper") / "examples"
    for file in sorted(folder.iterdir(), key=lambda f: (f.name != "wall_bracket.json", f.name)):
        if file.name.endswith(".json"):
            example = Example.model_validate(json.loads(file.read_text(encoding="utf-8")))
            example.recorded_chat = recorded_steps(example.info.id)
            example.info.has_recorded_chat = bool(example.recorded_chat)
            found[example.info.id] = example
    return found
