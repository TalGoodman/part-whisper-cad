"""The hook that keeps feedback-manager inside its folder, and its records."""

from __future__ import annotations

import json
import shutil
import subprocess
import sys
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import pytest
from feedback.check import blocked_calls
from feedback.collect import collect
from feedback.guard import allowed_file

from feedback import guard, rules
from tests.feedback import trial
from tests.feedback.fakes import FakeGitHub
from tests.feedback.trial import form


def read(path: object, tool: str = "Read") -> dict[str, object]:
    return {"tool_name": tool, "tool_input": {"file_path": path}}


def test_the_guard_and_the_scripts_use_the_same_folders() -> None:
    assert guard.INBOX == rules.INBOX
    assert guard.RECORDS == rules.ROUND / rules.GUARD


def test_only_files_in_the_inbox(tmp_path: Path) -> None:
    inbox = tmp_path / "inbox"
    for folder in (inbox, inbox / "deeper", tmp_path / "inbox-2"):
        folder.mkdir()
        (folder / "items-01.json").touch()
    for path in (tmp_path / "secret.json", inbox / "items.txt", inbox / "other.json"):
        path.touch()
    assert allowed_file(read(str(inbox / "items-01.json")), inbox) == "items-01.json"
    for path in (
        tmp_path / "secret.json",
        inbox,
        inbox / ".." / "secret.json",
        inbox / "deeper" / "items-01.json",
        inbox / "items.txt",
        inbox / "other.json",
        inbox / "items-02.json",
        tmp_path / "inbox-2" / "items-01.json",
        "feedback/inbox/items-01.json",
        "",
        None,
        7,
    ):
        given = path if path is None or path == 7 else str(path)
        assert allowed_file(read(given), inbox) is None
    assert allowed_file(read(str(inbox / "items-01.json"), "Write"), inbox) is None
    for call in (None, [], {}, {"tool_name": "Read"}, {"tool_name": "Read", "tool_input": []}):
        assert allowed_file(call, inbox) is None


class Copy:
    """A copy of the guard with its own folders, run the way the hook runs it."""

    def __init__(self, folder: Path) -> None:
        self.script = folder / "guard.py"
        shutil.copy(guard.__file__, self.script)
        self.inbox, self.round = folder / "inbox", folder / "round"
        self.records = self.round / "guard"

    def run(self, given: str) -> subprocess.CompletedProcess[str]:
        return subprocess.run(
            [sys.executable, "-I", str(self.script)],
            input=given,
            capture_output=True,
            text=True,
            check=False,
        )

    def written(self) -> list[dict[str, object]]:
        return [json.loads(path.read_text(encoding="utf-8")) for path in self.records.iterdir()]


@pytest.fixture
def copy(tmp_path: Path) -> Copy:
    return Copy(tmp_path)


def test_a_round_with_the_guard(copy: Copy) -> None:
    """Eleven messages are two files. All calls run at the same moment."""
    github = FakeGitHub()
    for number in range(11):
        github.add(f"Problem {number}", form(f"Problem {number}"))
    manifest = collect(github, None, copy.inbox, copy.round)
    good = [json.dumps(read(str(copy.inbox / name))) for name in manifest.files] * 3
    bad = [
        json.dumps(read(str(copy.script.parent / "a-secret-path.md"))),
        "not json",
        "",
        "[" * 9999,
    ]
    with ThreadPoolExecutor(10) as pool:
        done = list(pool.map(copy.run, good + bad))
    assert [one.returncode for one in done] == [0] * 6 + [2] * 4
    assert len(copy.written()) == 10
    assert all(set(record) == {"time", "allowed"} for record in copy.written())
    assert "secret" not in json.dumps(copy.written())
    assert blocked_calls(copy.records, manifest) == 4

    # A new collection starts without records.
    again = collect(github, None, copy.inbox, copy.round)
    with pytest.raises(rules.RoundError, match="did not run"):
        blocked_calls(copy.records, again)


def test_without_a_place_for_the_record_everything_is_blocked(copy: Copy) -> None:
    copy.inbox.mkdir()
    (copy.inbox / "items-01.json").touch()
    done = copy.run(json.dumps(read(str(copy.inbox / "items-01.json"))))
    assert done.returncode == 2
    assert "could not be written" in done.stderr


def test_a_trial_needs_the_guard_or_an_explicit_option(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.setattr(rules, "INBOX", tmp_path / "inbox")
    monkeypatch.setattr(rules, "ROUND", tmp_path / "round")
    assert trial.main(["prepare"]) == 0
    rules.write_json(tmp_path / "round" / "manager.json", {"items": [], "groups": []})
    assert trial.main(["score"]) == 1
    assert "The guard did not run" in capsys.readouterr().out
    assert not (tmp_path / "round" / "checked.json").exists()
    trial.main(["score", "--without-guard"])
    assert "WITHOUT THE GUARD" in capsys.readouterr().out
    checked = rules.read_model(tmp_path / "round" / "checked.json", rules.Checked)
    assert checked.blocked is None
