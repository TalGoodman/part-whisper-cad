"""The hook that keeps feedback-manager inside its folder."""

from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

import pytest
from feedback.guard import is_allowed

from feedback import guard, rules


def read(path: object, tool: str = "Read") -> dict[str, object]:
    return {"tool_name": tool, "tool_input": {"file_path": path}}


def test_only_files_in_the_inbox(tmp_path: Path) -> None:
    inbox = tmp_path / "inbox"
    inbox.mkdir()
    (tmp_path / "inbox-2").mkdir()
    assert is_allowed(read(str(inbox / "items-01.json")), inbox)
    for path in (
        tmp_path / "secret.json",
        inbox,
        inbox / ".." / "secret.json",
        inbox / "deeper" / "items.json",
        inbox / "items.txt",
        tmp_path / "inbox-2" / "items.json",
        "feedback/inbox/items-01.json",
        "",
        None,
        7,
    ):
        assert not is_allowed(read(path if path is None or path == 7 else str(path)), inbox)
    assert not is_allowed(read(str(inbox / "items-01.json"), "Write"), inbox)
    for call in (None, [], {}, {"tool_name": "Read"}, {"tool_name": "Read", "tool_input": []}):
        assert not is_allowed(call, inbox)


@pytest.mark.parametrize(
    ("given", "code"),
    [
        (json.dumps(read(str(rules.INBOX / "items-01.json"))), 0),
        (json.dumps(read(str(rules.ROOT / "README.md"))), 2),
        ("not json", 2),
        ("", 2),
    ],
)
def test_as_a_hook(given: str, code: int) -> None:
    done = subprocess.run(
        [sys.executable, "-I", guard.__file__],
        input=given,
        capture_output=True,
        text=True,
        check=False,
    )
    assert done.returncode == code
