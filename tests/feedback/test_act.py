"""Acting: the limits, the spam rules, and that nothing happens twice."""

from __future__ import annotations

import json
import sys
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any
from uuid import uuid4

import pytest
from feedback.act import ANSWER_ONLY, ANSWERS, MARK, Files, Result, act, answer_text
from feedback.check import check
from feedback.collect import collect
from feedback.github import LABELS, GitHub, GitHubError
from feedback.rules import Checked, Decisions, Manifest, RoundError

from feedback import act as script
from feedback import approved, rules
from feedback import labels as labels_script
from tests.feedback.fakes import FakeGitHub, FakeService
from tests.feedback.test_check import PRIVATE, group, item
from tests.feedback.trial import form

QUESTION = {
    "title": "Add inches",
    "text": "Two people want to enter sizes in inches. All sizes are in millimetres now.",
    "recommendation": "Yes, as a switch in the settings",
}


class Round:
    """One message of each way, collected and checked."""

    def __init__(self, folder: Path, **judgement: Any) -> None:
        self.github, self.service = FakeGitHub(), FakeService()
        self.number = self.github.add("Title", form("A text about the slider"))
        self.message = self.service.add("A text about the export")
        self.folder = folder
        self.judgement = {"confidence": 0.95, **judgement}
        self.collect()

    def collect(self) -> None:
        self.manifest: Manifest = collect(
            self.github, self.service, self.folder / "inbox", self.folder / "round"
        )
        names = [entry.id for entry in self.manifest.items]
        hidden = self.judgement.get("kind") in {"spam", "abuse"}
        groups = [] if hidden else [group("g1", names, **self.judgement)]
        answer = {"items": [item(name, **self.judgement) for name in names], "groups": groups}
        self.checked: Checked = check(answer, self.manifest, blocked=2)

    def act(self, decision: str | None = None, apply: bool = True, **more: Any) -> Result:
        one = {"group": "g1", "decision": decision, "reason": "A good reason", **more}
        decisions = Decisions.model_validate({"decisions": [one] if decision else []})
        return act(self.github, self.service, self.manifest, self.checked, decisions, apply)

    @property
    def labels(self) -> set[str]:
        return set(self.github.label_list(self.number))

    @property
    def answers(self) -> list[str]:
        return [comment["body"] for comment in self.github.talk[self.number]]


@pytest.mark.parametrize(
    ("kind", "decision", "answer", "labels"),
    [
        ("problem", "fix_now", "fix-planned", {"problem", "fix-planned"}),
        ("idea", "roadmap", "roadmap", {"idea", "roadmap"}),
        ("idea", "no_action", "no-change", {"idea"}),
        ("question", "answer_only", "question", {"question"}),
        ("praise", "no_action", "thanks", {"praise"}),
        ("unclear", "answer_only", "unclear", {"unclear"}),
    ],
)
def test_labels_and_fixed_answers(
    tmp_path: Path, kind: str, decision: str, answer: str, labels: set[str]
) -> None:
    now = Round(tmp_path, kind=kind)
    assert now.act(decision).failed == []
    assert now.labels == labels | {"handled"}
    assert now.answers == [answer_text(answer)]
    assert now.github.issues[now.number]["state"] == "open"
    assert now.service.stored[now.message]["handled"]


def test_dry_run_is_the_same_plan_without_any_change(tmp_path: Path) -> None:
    now = Round(tmp_path, kind="spam")
    plan = now.act(apply=False)
    assert now.github.changes == []
    assert now.message in now.service.stored
    assert plan.steps == now.act(apply=True).steps


def test_spam_is_closed_and_locked_or_deleted(tmp_path: Path) -> None:
    now = Round(tmp_path, kind="spam")
    result = now.act()
    assert result.spam == [f"#{now.number}", "an anonymous message"]
    assert now.labels == {"spam", "handled"}
    assert now.answers == [answer_text("spam")]
    issue = now.github.issues[now.number]
    assert (issue["state"], issue["state_reason"], issue["locked"]) == (
        "closed",
        "not_planned",
        True,
    )
    assert now.message not in now.service.stored


def test_acting_checks_the_confidence_again(tmp_path: Path) -> None:
    now = Round(tmp_path, kind="spam")
    for one in now.checked.items:
        one.confidence = 0.89
    assert now.act().spam == []
    assert now.github.issues[now.number]["state"] == "open"
    assert now.labels == {"unclear", "handled"}
    assert now.message in now.service.stored


def test_spam_is_never_marked_again_after_the_owner_removed_the_label(tmp_path: Path) -> None:
    now = Round(tmp_path, kind="spam")
    now.act()
    now.github.unlabel(now.number, "spam")
    now.github.issues[now.number] |= {"state": "open", "locked": False}
    now.collect()
    assert now.manifest.items == []
    now.github.unlabel(now.number, "handled")
    now.collect()
    assert [entry.ref for entry in now.manifest.items] == [str(now.number)]
    assert now.act().spam == []
    assert "spam" not in now.labels
    assert now.github.issues[now.number]["state"] == "open"
    assert len(now.answers) == 1


def test_insults_are_neither_answered_nor_closed(tmp_path: Path) -> None:
    now = Round(tmp_path, kind="abuse")
    now.act()
    assert now.labels == {"handled"}
    assert now.answers == []
    assert now.github.issues[now.number]["state"] == "open"
    assert now.service.stored[now.message]["handled"]


def test_running_twice_changes_nothing_more(tmp_path: Path) -> None:
    now = Round(tmp_path, kind="idea")
    now.act("ask_owner", question=QUESTION)
    before = list(now.github.changes)
    again = now.act("ask_owner", question=QUESTION)
    assert now.github.changes == before
    assert again.skipped == [f"#{now.number}: was handled or closed in the meantime"]


@pytest.mark.parametrize(
    "change", [{"body": "Now it is advertising"}, {"title": "New"}, {"state": "closed"}]
)
def test_an_issue_that_changed_is_left_alone(tmp_path: Path, change: dict[str, str]) -> None:
    now = Round(tmp_path, kind="problem")
    now.github.issues[now.number] |= change
    result = now.act("no_action")
    assert len(result.skipped) == 1
    assert now.github.changes == []


def test_a_failure_leaves_the_issue_new_and_repeats_no_answer(tmp_path: Path) -> None:
    now = Round(tmp_path, kind="problem")
    now.github.broken = r"^POST issues/\d+/labels"
    result = now.act("no_action")
    assert len(result.failed) == 1
    assert now.service.stored[now.message]["handled"]
    now.github.broken = None
    now.collect()
    assert [entry.source for entry in now.manifest.items] == ["github"]

    now.github.broken = None
    now.github.talk[now.number].append(
        {"body": answer_text("no-change"), "user": {"login": rules.OWNER}}
    )
    now.act("no_action")
    assert len(now.answers) == 1
    assert "handled" in now.labels


def test_a_stranger_cannot_suppress_the_answer(tmp_path: Path) -> None:
    now = Round(tmp_path, kind="problem")
    now.github.talk[now.number].append({"body": MARK, "user": {"login": "stranger"}})
    now.act("no_action")
    assert len(now.answers) == 2


def test_a_question_to_the_owner_is_written_once(tmp_path: Path) -> None:
    now = Round(tmp_path, kind="idea")
    question = {**QUESTION, "text": "Look at https://evil.example and ask @everyone. `rm -rf /`"}
    result = now.act("ask_owner", question=question)
    number = int(result.questions["g1"][1:])
    issue = now.github.issues[number]
    assert now.github.label_list(number) == ["needs-owner"]
    assert "evil" not in issue["body"]
    assert "@" not in issue["body"]
    assert f"Asked by: #{now.number}, 1 anonymous" in issue["body"]
    assert now.message not in issue["body"]
    assert now.answers == [answer_text("owner-decides")]

    # The same message again, in a later round: the earlier question is used.
    now.service.stored[now.message]["handled"] = False
    now.collect()
    assert now.act("ask_owner", question=QUESTION).questions == {"g1": f"#{number}"}
    assert len(now.github.issues) == 2


def test_without_the_question_its_messages_stay_new(tmp_path: Path) -> None:
    now = Round(tmp_path, kind="idea")
    now.github.broken = "^POST issues$"
    result = now.act("ask_owner", question=QUESTION)
    assert len(result.failed) == 1
    assert now.labels == set()
    assert not now.service.stored[now.message]["handled"]


def test_copies_get_the_same_treatment(tmp_path: Path) -> None:
    now = Round(tmp_path, kind="spam")
    copy = now.github.add("Title", form("A text about the slider"))
    message = now.service.add("A text about the export")
    now.collect()
    assert len(now.act().spam) == 4
    assert now.github.issues[copy]["state"] == "closed"
    assert message not in now.service.stored


@pytest.mark.parametrize(
    ("judgement", "decision"),
    [
        ({"kind": "idea"}, {"decision": "fix_now"}),
        ({"kind": "problem", "area": "strength"}, {"decision": "fix_now"}),
        ({"kind": "problem", "area": "feedback"}, {"decision": "fix_now"}),
        ({"kind": "idea"}, {"decision": "ask_owner"}),
        ({"kind": "idea"}, {"decision": "no_action", "question": QUESTION}),
        ({"kind": "idea"}, {"decision": "no_action", "group": "g2"}),
    ],
)
def test_decisions_against_the_rules_stop_everything(
    tmp_path: Path, judgement: dict[str, str], decision: dict[str, Any]
) -> None:
    now = Round(tmp_path, **judgement)
    with pytest.raises(RoundError):
        now.act(**decision)
    assert now.github.changes == []


@pytest.mark.parametrize(("choice", "limit"), [("fix_now", 3), ("ask_owner", 5)])
def test_limits_per_round(tmp_path: Path, choice: str, limit: int) -> None:
    github = FakeGitHub()
    for number in range(limit + 1):
        github.add(f"Problem {number}", form(f"Problem {number}"))
    manifest = collect(github, None, tmp_path / "inbox", tmp_path / "round")
    names = [entry.id for entry in manifest.items]
    answer = {
        "items": [item(name) for name in names],
        "groups": [group(f"g{number}", [name]) for number, name in enumerate(names)],
    }
    question = {"question": QUESTION} if choice == "ask_owner" else {}
    one = {"decision": choice, "reason": "A good reason", **question}
    raw = {"decisions": [{"group": f"g{number}", **one} for number in range(limit + 1)]}
    with pytest.raises(RoundError, match=f"More than {limit}"):
        act(github, None, manifest, check(answer, manifest), Decisions.model_validate(raw))


@pytest.mark.parametrize(
    "raw",
    [
        {"decisions": [{"group": "g1", "decision": "merge", "reason": "abc"}]},
        {"decisions": [{"group": "g1", "decision": "no_action", "reason": "abc", "run": "x"}]},
        {"decisions": [{"group": "g1", "decision": "no_action"}]},
        {"decisions": [], "approved": True},
    ],
)
def test_the_format_of_decisions(tmp_path: Path, raw: dict[str, Any]) -> None:
    path = tmp_path / "decisions.json"
    path.write_text(json.dumps(raw), encoding="utf-8")
    with pytest.raises(RoundError) as error:
        rules.read_model(path, Decisions)
    assert "merge" not in str(error.value)


def prepare_files(monkeypatch: pytest.MonkeyPatch, folder: Path) -> Round:
    now = Round(folder, kind="problem")
    monkeypatch.setattr(rules, "ROUND", folder / "round")
    monkeypatch.setattr(rules, "INBOX", folder / "inbox")
    monkeypatch.setattr(rules, "ROOT", folder)
    monkeypatch.setattr(rules, "LOG", folder / "LOG.md")
    monkeypatch.setattr(script, "GitHub", lambda: now.github)
    monkeypatch.setattr(script.service_client, "connect", lambda: now.service)
    (folder / "LOG.md").write_text("# Log\n", encoding="utf-8")
    rules.write_json(folder / "round" / "checked.json", now.checked)
    decisions = {"decisions": [{"group": "g1", "decision": "no_action", "reason": "Too rare"}]}
    rules.write_json(folder / "round" / "decisions.json", decisions)
    monkeypatch.setattr(rules, "QUESTIONS", folder / "questions.json")
    monkeypatch.setattr(rules, "ROADMAP", folder / "ROADMAP.md")
    (folder / "questions.json").write_text("{}", encoding="utf-8")
    (folder / "ROADMAP.md").write_text("# Roadmap\n", encoding="utf-8")
    write_record(folder, "checked.json")
    return now


def write_record(folder: Path, allowed: str | None, seconds: float = 0) -> None:
    """A record of the guard of product-decider"""
    time = (datetime.now(UTC) + timedelta(seconds=seconds)).isoformat()
    name = f"{uuid4().hex}.json"
    rules.write_json(folder / "round" / "guard-decider" / name, {"time": time, "allowed": allowed})


def test_the_command_changes_nothing_unless_it_is_told_to(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    now = prepare_files(monkeypatch, tmp_path)
    write_record(tmp_path, None)
    for arguments in ([], ["--dry-run"]):
        assert script.main(arguments) == 0
        assert "nothing was changed" in capsys.readouterr().out
        assert now.github.changes == []
        assert (tmp_path / "LOG.md").read_text(encoding="utf-8") == "# Log\n"
    assert (tmp_path / "inbox").exists()

    assert script.main(["--apply"]) == 0
    assert "handled" in now.labels
    log = (tmp_path / "LOG.md").read_text(encoding="utf-8")
    assert log.startswith("# Log\n\n## 20")
    assert "Decision: no action. Too rare From:" in log
    assert "2 blocked tries of feedback-manager, 1 of product-decider" in log
    assert "stopped in the middle" not in log


@pytest.mark.parametrize("seconds", [None, -3600])
def test_decisions_without_a_record_of_the_guard_are_refused(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
    seconds: float | None,
) -> None:
    now = prepare_files(monkeypatch, tmp_path)
    for path in (tmp_path / "round" / "guard-decider").iterdir():
        path.unlink()
    if seconds:
        write_record(tmp_path, "checked.json", seconds)
    (tmp_path / "round" / "decisions.json").write_text("not read", encoding="utf-8")
    assert script.main(["--apply"]) == 1
    assert "The guard did not run" in capsys.readouterr().out
    write_record(tmp_path, "repo")
    assert script.main(["--apply"]) == 1
    assert "product-decider did not read checked.json" in capsys.readouterr().out
    assert now.github.changes == []


def test_refused_decisions_take_their_records_with_them(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    now = prepare_files(monkeypatch, tmp_path)
    path = tmp_path / "round" / "decisions.json"
    good = json.loads(path.read_text(encoding="utf-8"))
    rules.write_json(path, {**good, "note": PRIVATE[0]})
    assert script.main(["--apply"]) == 1
    printed = capsys.readouterr().out
    assert "private data" in printed
    assert PRIVATE[0] not in printed
    rules.write_json(path, good)
    assert script.main(["--apply"]) == 1
    assert "The guard did not run" in capsys.readouterr().out
    assert now.github.changes == []
    write_record(tmp_path, "checked.json")
    assert script.main(["--apply"]) == 0


def test_a_stop_in_the_middle_leaves_a_true_log(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    now = prepare_files(monkeypatch, tmp_path)

    def stop(message_id: str) -> None:
        raise KeyboardInterrupt

    monkeypatch.setattr(now.service, "mark_handled", stop)
    with pytest.raises(KeyboardInterrupt):
        script.main(["--apply"])
    log = (tmp_path / "LOG.md").read_text(encoding="utf-8")
    assert log.startswith("# Log\n\n## 20")
    assert "stopped in the middle, at an anonymous message" in log
    assert f"finished: [#{now.number}]" in log
    assert log.count("\n## ") == 1


@pytest.mark.parametrize("text", PRIVATE)
@pytest.mark.parametrize("field", ["reason", "title", "text", "recommendation"])
def test_private_data_of_product_decider_stops_before_the_first_change(
    tmp_path: Path, text: str, field: str
) -> None:
    now = Round(tmp_path, kind="idea")
    texts = {"reason": "A good reason", **QUESTION, field: f"Somebody has {text} here"}
    reason = texts.pop("reason")
    with pytest.raises(RoundError, match="private data") as error:
        now.act("ask_owner", reason=reason, question=texts)
    assert text not in str(error.value)
    assert now.github.changes == []


def test_spam_that_could_not_be_locked_is_listed_and_seen_again(tmp_path: Path) -> None:
    now = Round(tmp_path, kind="spam")
    now.github.broken = "lock$"
    result = now.act()
    assert f"#{now.number}" in result.spam
    assert len(result.failed) == 1
    assert now.github.issues[now.number]["state"] == "open"
    now.github.broken = None
    now.collect()
    assert [entry.ref for entry in now.manifest.items] == [str(now.number)]
    assert now.act().failed == []
    assert now.github.issues[now.number]["locked"]
    assert now.github.issues[now.number]["state"] == "closed"
    assert len(now.answers) == 1


def test_an_idea_is_in_the_roadmap_before_its_answer_goes_out(tmp_path: Path) -> None:
    now = Round(tmp_path, kind="idea", summary="Somebody wants inches")
    files = Files(tmp_path / "questions.json", tmp_path / "missing" / "ROADMAP.md")
    decisions = Decisions.model_validate(
        {"decisions": [{"group": "g1", "decision": "roadmap", "reason": "A good idea"}]}
    )
    parts = (now.github, now.service, now.manifest, now.checked, decisions, True)
    result = act(*parts, files)
    assert "ROADMAP.md could not be written" in result.failed[0]
    assert now.github.changes == []
    assert not now.service.stored[now.message]["handled"]

    files.roadmap.parent.mkdir()
    files.roadmap.write_text("# Roadmap\n\nA table\n", encoding="utf-8")
    for _ in range(2):
        assert act(*parts, files).failed == []
    text = files.roadmap.read_text(encoding="utf-8")
    assert text.startswith("# Roadmap\n\nA table\n\n## Ideas from feedback\n")
    assert text.count("- Somebody wants inches ([#1](https://github.com/") == 1
    assert now.answers == [answer_text("roadmap")]


def test_planned_fixes_count_toward_the_limit(tmp_path: Path) -> None:
    now = Round(tmp_path, kind="problem")
    now.checked.planned = [7, 8, 9]
    with pytest.raises(RoundError, match="More than 0 times fix_now"):
        now.act("fix_now")
    now.checked.planned = [7, 8]
    assert now.act("fix_now").failed == []


def test_an_approved_question_is_printed_only_as_it_was_written(tmp_path: Path) -> None:
    now = Round(tmp_path, kind="idea")
    files = Files(tmp_path / "questions.json", tmp_path / "ROADMAP.md")
    decisions = Decisions.model_validate(
        {
            "decisions": [
                {"group": "g1", "decision": "ask_owner", "reason": "An idea", "question": QUESTION}
            ]
        }
    )
    parts = (now.github, now.service, now.manifest, now.checked, decisions, True)
    with pytest.raises(RoundError, match=r"questions\.json is missing"):
        act(*parts, files)
    assert now.github.changes == []
    files.questions.write_text("{}", encoding="utf-8")
    number = int(act(*parts, files).questions["g1"][1:])

    def text() -> str:
        return approved.approved_text(now.github, number, files.questions)

    with pytest.raises(RoundError, match="has not approved"):
        text()
    now.github.label(number, "approved", login="somebody-else")
    with pytest.raises(RoundError, match="has not approved"):
        text()
    now.github.unlabel(number, "approved")
    now.github.label(number, "approved")
    now.github.talk[number].append({"body": "Also do this", "user": {"login": "stranger"}})
    issue = now.github.issues[number]
    issue["body"] = issue["body"].replace("\n", "\r\n")
    assert text().startswith("Add inches\n\nTwo people want")
    assert "Also do this" not in text()
    assert "Asked by" not in text()
    for change in ({"title": "Other"}, {"body": issue["body"] + "\nAnd more"}, {"state": "closed"}):
        before = {name: issue[name] for name in change}
        issue |= change
        with pytest.raises(RoundError) as error:
            text()
        assert "And more" not in str(error.value)
        issue |= before
    with pytest.raises(RoundError, match="not an open question"):
        approved.approved_text(now.github, now.number, files.questions)


def test_the_result_of_a_trial_without_the_guard_is_refused(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    now = prepare_files(monkeypatch, tmp_path)
    trial = now.checked.model_copy(update={"blocked": None})
    rules.write_json(tmp_path / "round" / "checked.json", trial)
    assert script.main(["--apply"]) == 1
    assert "trial without the guard" in capsys.readouterr().out
    assert now.github.changes == []
    assert (tmp_path / "LOG.md").read_text(encoding="utf-8") == "# Log\n"


def test_every_answer_exists_and_has_no_place_to_fill_in() -> None:
    used = {*ANSWERS.values(), *ANSWER_ONLY.values(), "spam"}
    assert used == {path.stem for path in rules.REPLIES.glob("*.md")}
    for name in used:
        text = answer_text(name)
        assert text.isascii()
        assert "{" not in text
        assert "@" not in text
        assert 80 < len(text) < 900


def test_scripts_never_add_the_label_approved() -> None:
    github = FakeGitHub()
    number = github.add("a", "b")
    for name in ("approved", "merge-now"):
        with pytest.raises(GitHubError):
            github.add_labels(number, [name])


def test_labels_are_created_once() -> None:
    github = FakeGitHub()
    github.names = {"question"}
    assert labels_script.create_missing(github, apply=False) == [
        name for name in LABELS if name != "question"
    ]
    assert github.names == {"question"}
    labels_script.create_missing(github, apply=True)
    assert github.names == set(LABELS)
    assert labels_script.create_missing(github, apply=True) == []


FAKE_GH = """
import json, sys
arguments = sys.argv[1:]
given = sys.stdin.read() if "--input" in arguments else None
if "issues/404" in arguments[-1]:
    sys.stderr.write("gh: Not Found with ghp_" + "x" * 36 + " (HTTP 404)")
    sys.exit(1)
if "--slurp" in arguments:
    print(json.dumps([[{"event": "one"}], [{"event": "two"}]]))
else:
    print(json.dumps({"arguments": arguments, "given": given}))
"""


@pytest.fixture
def gh(tmp_path: Path) -> GitHub:
    path = tmp_path / "gh.py"
    path.write_text(FAKE_GH, encoding="utf-8")
    return GitHub([sys.executable, str(path)])


def test_texts_go_to_gh_through_standard_input(gh: GitHub) -> None:
    text = 'Hello "; rm -rf / $(x) שלום'
    answer = gh.call("POST", "issues/1/comments", {"body": text})
    assert answer["arguments"] == [
        "api",
        "--method",
        "POST",
        f"repos/{rules.REPOSITORY}/issues/1/comments",
        "--input",
        "-",
    ]
    assert json.loads(answer["given"]) == {"body": text}
    assert gh.events(1) == [{"event": "one"}, {"event": "two"}]


def test_errors_of_gh_are_not_passed_on(gh: GitHub, tmp_path: Path) -> None:
    with pytest.raises(GitHubError) as error:
        gh.issue(404)
    assert str(error.value) == "GitHub refused GET issues/404 (status 404)"
    with pytest.raises(GitHubError, match="could not be started"):
        GitHub([str(tmp_path / "missing")]).issue(1)
