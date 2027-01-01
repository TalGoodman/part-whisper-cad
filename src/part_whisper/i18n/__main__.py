"""Tries the catalog, also without the app.

uv run python -m part_whisper.i18n "Wall thickness"    shows a text in every language
uv run python -m part_whisper.i18n                     answers lines of JSON until the input ends,
                                                       {"language": "de", "texts": [...]} each.
                                                       The made-up server of the browser tests
                                                       uses this.
"""

from __future__ import annotations

import json
import sys

from part_whisper.i18n import LANGUAGES, gaps, translate


def main(texts: list[str]) -> None:
    sys.stdin.reconfigure(encoding="utf-8")  # type: ignore[union-attr]
    sys.stdout.reconfigure(encoding="utf-8")  # type: ignore[union-attr]
    for text in texts:
        for language in LANGUAGES:
            print(f"{language}: {translate(text, language)}")
        if missing := gaps(text):
            print("not in the catalog:", *missing, sep="\n    ")
    if texts:
        return
    for line in sys.stdin:
        asked = json.loads(line)
        done = [translate(text, asked["language"]) for text in asked["texts"]]
        print(json.dumps({"texts": done}), flush=True)


if __name__ == "__main__":
    main(sys.argv[1:])
