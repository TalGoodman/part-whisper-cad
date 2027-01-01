"""Keeps the agent feedback-manager inside feedback/inbox/, and leaves a record of every call.

It runs as a hook before every tool call of that agent, with the call as JSON on standard input.
Only "Read" of one of the files of this round passes. Exit code 2 blocks a call, and everything that
is unclear is blocked too.

Claude Code skips this hook without a message when nobody has trusted the folder. That is why every
call leaves one small file in feedback/round/guard/: the time, and the name of the file that may be
read, or null when the call was blocked. feedback.check refuses a reply without these records.
"""

from __future__ import annotations

import json
import re
import sys
import time
import uuid
from datetime import UTC, datetime
from pathlib import Path

INBOX = Path(__file__).resolve().parent / "inbox"
RECORDS = Path(__file__).resolve().parent / "round" / "guard"
"""Made by feedback.collect. Without it there is no round, and nothing may be read."""
NAME = re.compile(r"items-[0-9]{2}\.json")


def allowed_file(call: object, inbox: Path = INBOX) -> str | None:
    """The name of the file that this call may read, or None to block it."""
    if not isinstance(call, dict) or call.get("tool_name") != "Read":
        return None
    given = call.get("tool_input")
    path = given.get("file_path") if isinstance(given, dict) else None
    if not isinstance(path, str) or not Path(path).is_absolute():
        return None
    # "resolve" also follows "..", links and short names of Windows.
    real = Path(path).resolve()
    inside = real.parent == inbox.resolve() and NAME.fullmatch(real.name) and real.is_file()
    return real.name if inside else None


def write_record(allowed: str | None, folder: Path = RECORDS) -> None:
    """One new file per call, so that calls at the same moment can't disturb each other."""
    record = {"time": datetime.now(UTC).isoformat(), "allowed": allowed}
    with (folder / f"{time.time_ns()}-{uuid.uuid4().hex}.json").open("x", encoding="utf-8") as file:
        file.write(json.dumps(record))


def main() -> int:
    try:
        allowed = allowed_file(json.load(sys.stdin))
    except Exception:
        # Any error, because another exit code than 2 might let the call pass.
        allowed = None
    try:
        write_record(allowed)
    except Exception:
        print("Blocked, because the record of this call could not be written.", file=sys.stderr)
        return 2
    if allowed:
        return 0
    print("Only the items files in feedback/inbox/ may be read.", file=sys.stderr)
    return 2


if __name__ == "__main__":
    sys.exit(main())
