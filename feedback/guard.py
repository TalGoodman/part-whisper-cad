"""Keeps the agent feedback-manager inside feedback/inbox/. It runs as a hook before each of its
tool calls, gets the call as JSON, and answers with exit code 2 to block it.

Everything that is not clearly a file in that folder is blocked, also when the input can't be read.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

INBOX = Path(__file__).resolve().parent / "inbox"


def is_allowed(call: object, inbox: Path = INBOX) -> bool:
    if not isinstance(call, dict) or call.get("tool_name") != "Read":
        return False
    given = call.get("tool_input")
    path = given.get("file_path") if isinstance(given, dict) else None
    if not isinstance(path, str) or not Path(path).is_absolute():
        return False
    # "resolve" also follows "..", links and short names of Windows.
    real = Path(path).resolve()
    return real.parent == inbox.resolve() and real.suffix == ".json"


def main() -> int:
    try:
        allowed = is_allowed(json.load(sys.stdin))
    except (ValueError, OSError, RecursionError):
        allowed = False
    if allowed:
        return 0
    print("Only the .json files in feedback/inbox/ may be read.", file=sys.stderr)
    return 2


if __name__ == "__main__":
    sys.exit(main())
