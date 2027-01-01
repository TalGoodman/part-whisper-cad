"""Keeps the two agents of a feedback round inside their files, and leaves a record of every call.

It runs as a hook before every tool call of an agent, with the call as JSON on standard input. Exit
code 2 blocks the call, and everything that is unclear is blocked too.

    guard.py                    feedback-manager: reads the items files in feedback/inbox/
    guard.py product-decider    reads and searches files that Git tracks, and the checked summaries

Claude Code skips this hook without a message when nobody has trusted the folder. That is why every
call leaves one small file in feedback/round/: the time, and what was allowed, or null when the call
was blocked. feedback.check and feedback.act refuse a reply without these records.
"""

from __future__ import annotations

import json
import os
import re
import subprocess
import sys
import time
import uuid
from datetime import UTC, datetime
from pathlib import Path

FEEDBACK = Path(__file__).resolve().parent
ROOT = FEEDBACK.parent
INBOX = FEEDBACK / "inbox"
CHECKED = FEEDBACK / "round" / "checked.json"
RECORDS = {
    "feedback-manager": FEEDBACK / "round" / "guard",
    "product-decider": FEEDBACK / "round" / "guard-decider",
}
"""Made by feedback.collect. Without them there is no round, and nothing may be read."""
ITEMS = re.compile(r"items-[0-9]{2}\.json")
SEARCH_OPTIONS = {
    "pattern", "path", "glob", "type", "output_mode", "head_limit", "offset", "multiline",
    "context", "-A", "-B", "-C", "-i", "-n", "-o",
}  # fmt: skip
NAMES = re.compile(r"(?!.*(?:\.\.|//|[{, ]/))[\w.*?{}\[\],! -][\w.*?{}\[\],!/ -]*")
"""A pattern for file names that stays below its folder"""


def real_path(path: object, folder: object = None) -> Path | None:
    """The place on the disk, after "..", links and short names of Windows. None if unclear."""
    if not isinstance(path, str) or not path or path != path.strip() or "\0" in path:
        return None
    # Another computer. Even looking there would send something out.
    if re.match(r"[\\/]{2}", path):
        return None
    if not Path(path).is_absolute():
        if not isinstance(folder, str) or not Path(folder).is_absolute():
            return None
        path = str(Path(folder) / path)
    real = Path(path).resolve()
    return real if real.exists() else None


def given_to(call: object) -> tuple[str, dict[str, object]] | None:
    if not isinstance(call, dict):
        return None
    tool, given = call.get("tool_name"), call.get("tool_input")
    return (tool, given) if isinstance(tool, str) and isinstance(given, dict) else None


def allowed_file(call: object, inbox: Path = INBOX) -> str | None:
    """For feedback-manager: the name of the items file that this call may read, or None."""
    known = given_to(call)
    if not known or known[0] != "Read":
        return None
    real = real_path(known[1].get("file_path"))
    inside = real and real.parent == inbox.resolve() and ITEMS.fullmatch(real.name)
    return real.name if real and inside and real.is_file() else None


def git_files(root: Path, *arguments: str) -> list[str]:
    done = subprocess.run(  # noqa: S603
        ["git", "--literal-pathspecs", "ls-files", "-z", *arguments],  # noqa: S607
        cwd=root,
        capture_output=True,
        check=True,
        timeout=20,
    )
    return [name for name in done.stdout.decode("utf-8").split("\0") if name]


def is_secret(name: str) -> bool:
    file = name.rsplit("/", 1)[-1].lower()
    return file.startswith((".env", ".dev.vars")) and file != ".env.example"


def may_see(real: Path, root: Path) -> bool:
    """A file that Git tracks, or a folder that holds nothing else."""
    if real == root or not real.is_relative_to(root):
        return False
    name = real.relative_to(root).as_posix()
    tracked = git_files(root, "--", name)
    if not tracked or any(is_secret(one) for one in tracked):
        return False
    if real.is_file():
        return tracked == [name]
    # Without the ignore rules, so that this also finds .env files, packages and the inbox.
    others = git_files(root, "--others", "--", name)
    return all(one.endswith(".pyc") and "__pycache__/" in one for one in others)


def allowed_view(call: object, root: Path = ROOT, checked: Path = CHECKED) -> str | None:
    """For product-decider: "checked.json", "repo" for anything that is public, or None."""
    known = given_to(call)
    if not known:
        return None
    tool, given = known
    if tool == "Read":
        real = real_path(given.get("file_path"))
        if real and real == checked.resolve() and real.is_file():
            return "checked.json"
        return "repo" if real and real.is_file() and may_see(real, root.resolve()) else None
    if tool not in {"Grep", "Glob"} or not set(given) <= SEARCH_OPTIONS:
        return None
    names = given.get("pattern") if tool == "Glob" else given.get("glob", "*")
    if not isinstance(names, str) or not NAMES.fullmatch(names):
        return None
    folder = call.get("cwd") if isinstance(call, dict) else None
    real = real_path(given.get("path", folder), folder)
    return "repo" if real and may_see(real, root.resolve()) else None


def write_record(allowed: str | None, folder: Path) -> None:
    """One new file per call, so that calls at the same moment can't disturb each other."""
    record = {"time": datetime.now(UTC).isoformat(), "allowed": allowed}
    with (folder / f"{time.time_ns()}-{uuid.uuid4().hex}.json").open("x", encoding="utf-8") as file:
        file.write(json.dumps(record))


def main() -> int:
    agent = sys.argv[1] if len(sys.argv) > 1 else "feedback-manager"
    try:
        # Variables such as GIT_DIR would let Git look at another repo.
        for name in [name for name in os.environ if name.startswith("GIT_")]:
            del os.environ[name]
        call = json.loads(sys.stdin.buffer.read().decode("utf-8"))
        allowed = allowed_file(call) if agent == "feedback-manager" else allowed_view(call)
    except Exception:
        # Any error, because another exit code than 2 might let the call pass.
        allowed = None
    try:
        write_record(allowed, RECORDS[agent])
    except Exception:
        print("Blocked, because the record of this call could not be written.", file=sys.stderr)
        return 2
    if allowed:
        return 0
    if agent == "feedback-manager":
        print("Only the items files in feedback/inbox/ may be read.", file=sys.stderr)
    else:
        print(
            "Only feedback/round/checked.json and files that Git tracks. Grep and Glob need a path "
            "with nothing else in it, such as src, web/src, tests or docs.",
            file=sys.stderr,
        )
    return 2


if __name__ == "__main__":
    sys.exit(main())
