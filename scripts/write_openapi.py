"""Writes web/openapi.json, from which the front end gets its types."""

import json
from pathlib import Path

from part_whisper.server.app import create_app

target = Path(__file__).parents[1] / "web" / "openapi.json"
target.parent.mkdir(exist_ok=True)
text = json.dumps(create_app().openapi(), indent=1, sort_keys=True) + "\n"
target.write_text(text, encoding="utf-8", newline="\n")
