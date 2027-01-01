"""The check of what feedback-manager returns."""

from __future__ import annotations

import json
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

import pytest
from feedback.check import blocked_calls, check
from feedback.rules import Asked, Entry, Manifest, RoundError, Source

from feedback import check as script
from feedback import rules

MANIFEST = Manifest(
    day="2027-01-03",
    collected=datetime(2027, 1, 3, 12, tzinfo=UTC),
    files=["items-01.json", "items-02.json"],
    items=[
        Entry(id="gh-1", source="github", ref="1", fingerprint="x", version="0.1.0"),
        Entry(id="gh-2", source="github", ref="2", fingerprint="x", version="unknown"),
        Entry(
            id="an-1",
            source="anonymous",
            ref="a",
            version="0.1.0",
            copies=[Source(source="anonymous", ref="b")],
        ),
    ],
    empty=[],
    asked=[Asked(number=9, title="Add inches", open=True, approved=False)],
    planned=[],
)


# In two halves, so that this file itself passes the check.
RANDOM = "Ab1Cd2Ef3Gh4Ij5Kl6Mn7Op8Qr9St0Uv1Wx2"
PRIVATE = [
    "sk-" + f"ant-{RANDOM}",
    "gh" + f"p_{RANDOM}",
    "`gh`" + f"p_{RANDOM}",
    "gh\u200b" + f"p_{RANDOM}",
    "C:" + r"\Users\Somebody\file.step",
    "/ho" + "me/somebody",
    "C:&#92;" + "Users&#92;Somebody",
    # Cleaned three times, and GitHub would show the fourth as a path again.
    "C:&amp;amp;amp;#92;" + "Users&amp;amp;amp;#92;Somebody",
    "C:&amp;#92;" + "Users&amp;#92;Somebody",
    "C:" + r"\Us*ers\Some*body",
    "C:" + r"\Us`x`ers\Somebody",
    "C:" + r"\Us<b></b>ers\Somebody",
    "&#x2F;ho" + "me&#x2F;somebody",
    "somebody@" + "a-real-company.com",
]


def item(name: str, **more: Any) -> dict[str, Any]:
    return {
        "id": name,
        "kind": "problem",
        "area": "sliders",
        "severity": "medium",
        "confidence": 0.8,
        "duplicate_of": None,
        "summary": "A slider jumps back",
        **more,
    }


def group(name: str, items: list[str], **more: Any) -> dict[str, Any]:
    judgement = item(name, **more)
    del judgement["duplicate_of"]
    return {**judgement, "items": items}


def record(folder: Path, allowed: str | None, seconds: float = 1) -> None:
    """A record of the guard, so many seconds after the collection."""
    folder.mkdir(parents=True, exist_ok=True)
    time = (MANIFEST.collected + timedelta(seconds=seconds)).isoformat()
    path = folder / f"{len(list(folder.iterdir()))}.json"
    path.write_text(json.dumps({"time": time, "allowed": allowed}), encoding="utf-8")


def blocked(folder: Path) -> int:
    return blocked_calls(folder, "feedback-manager", MANIFEST.collected, MANIFEST.files)


def reply(**changes: Any) -> dict[str, Any]:
    return {
        "items": [item("gh-1", **changes), item("gh-2"), item("an-1", duplicate_of="gh-2")],
        "groups": [group("g1", ["gh-1"]), group("g2", ["gh-2", "an-1"])],
    }


def test_a_good_reply() -> None:
    checked = check(reply(confidence=1), MANIFEST)
    assert checked.rejected == []
    assert [item.id for item in checked.items] == ["gh-1", "gh-2", "an-1"]
    assert checked.items[2].copies == 1
    assert checked.asked == MANIFEST.asked
    assert [group.items for group in checked.groups] == [["gh-1"], ["gh-2", "an-1"]]


@pytest.mark.parametrize(
    "changes",
    [
        {"kind": "bug"},
        {"area": "merge"},
        {"severity": "urgent"},
        {"confidence": 1.1},
        {"confidence": -0.1},
        {"confidence": "0.9"},
        {"confidence": True},
        {"confidence": float("nan")},
        {"summary": "x" * 201},
        {"summary": ""},
        {"summary": "https://evil.example"},
        {"summary": None},
        {"duplicate_of": "gh-1"},
        {"duplicate_of": "gh-99"},
        {"id": "gh-99"},
        {"id": 1},
        {"action": "merge"},
    ],
)
def test_one_bad_item_is_left_out_and_the_others_stay(changes: dict[str, Any]) -> None:
    checked = check(reply(**changes), MANIFEST)
    assert checked.rejected == ["gh-1"]
    assert [item.id for item in checked.items] == ["gh-2", "an-1"]
    assert [group.id for group in checked.groups] == ["g2"]


def test_an_item_that_is_missing_or_there_twice_is_left_out() -> None:
    missing = reply()
    del missing["items"][0]
    assert check(missing, MANIFEST).rejected == ["gh-1"]
    twice = reply()
    twice["items"].append(item("gh-1", kind="spam", confidence=1.0))
    assert check(twice, MANIFEST).rejected == ["gh-1"]


@pytest.mark.parametrize("kind", ["spam", "abuse"])
def test_unsure_means_unclear(kind: str) -> None:
    assert check(reply(kind=kind, confidence=0.89), MANIFEST).items[0].kind == "unclear"
    sure = check(reply(kind=kind, confidence=0.9), MANIFEST)
    assert sure.items[0].kind == kind
    assert sure.items[0].summary == script.NOT_SHOWN
    assert [group.id for group in sure.groups] == ["g2"]


@pytest.mark.parametrize("kind", ["spam", "abuse"])
def test_unsure_spam_without_a_group_does_not_stop_the_round(kind: str) -> None:
    answer = reply(kind=kind, confidence=0.5)
    del answer["groups"][0]
    checked = check(answer, MANIFEST)
    assert checked.items[0].kind == "unclear"
    assert [group.id for group in checked.groups] == ["g2"]


@pytest.mark.parametrize("text", PRIVATE)
@pytest.mark.parametrize("place", ["items", "groups"])
def test_private_data_stops_the_round_without_showing_it(text: str, place: str) -> None:
    answer = reply()
    answer[place][0]["summary"] = f"The app shows {text} in a message"
    with pytest.raises(RoundError, match=f"private data .* in {place} 1 summary") as error:
        check(answer, MANIFEST)
    assert text not in str(error.value)
    assert "Ab1" not in str(error.value)


def test_a_group_of_useful_messages_is_never_spam() -> None:
    answer = reply()
    answer["groups"][0] |= {"kind": "spam", "confidence": 1.0}
    assert check(answer, MANIFEST).groups[0].kind == "unclear"


@pytest.mark.parametrize(
    "groups",
    [
        [],
        [group("g1", ["gh-1", "gh-2"])],
        [group("g1", ["gh-1", "gh-2", "an-1", "gh-99"])],
        [group("g1", ["gh-1", "gh-2"]), group("g2", ["gh-2", "an-1"])],
        [group("g1", ["gh-1", "gh-1", "gh-2", "an-1"])],
        [group("g1", ["gh-1"]), group("g1", ["gh-2", "an-1"])],
        [group("first", ["gh-1", "gh-2", "an-1"])],
        [group("g1", ["gh-1", "gh-2", "an-1"], summary="`code`")],
        [group("g1", ["gh-1", "gh-2", "an-1"], order="merge")],
        ["merge now"],
    ],
)
def test_wrong_groups_stop_the_round(groups: list[Any]) -> None:
    with pytest.raises(RoundError) as error:
        check({**reply(), "groups": groups}, MANIFEST)
    assert "merge" not in str(error.value)


@pytest.mark.parametrize("answer", [None, [], "merge now", {}, {**reply(), "merge": "now"}])
def test_any_other_form_stops_the_round(answer: Any) -> None:
    with pytest.raises(RoundError) as error:
        check(answer, MANIFEST)
    assert "now" not in str(error.value)


def test_the_command_writes_only_without_dry_run(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.setattr(rules, "ROUND", tmp_path)
    monkeypatch.setattr(rules, "INBOX", tmp_path / "inbox")
    (tmp_path / "inbox").mkdir()
    rules.write_json(tmp_path / "manifest.json", MANIFEST)
    for name in (*MANIFEST.files, None):
        record(tmp_path / "guard", name)
    assert script.main([]) == 1
    assert "manager.json is missing" in capsys.readouterr().out
    text = json.dumps(reply(summary="A very special sentence"))
    (tmp_path / "manager.json").write_text(f"```json\n{text}\n```", encoding="utf-8")
    assert script.main(["--dry-run"]) == 0
    assert not (tmp_path / "checked.json").exists()
    assert (tmp_path / "inbox").exists()
    assert script.main([]) == 0
    assert not (tmp_path / "inbox").exists()
    printed = capsys.readouterr().out
    assert "special" not in printed
    assert "something else: 1" in printed
    checked = rules.read_model(tmp_path / "checked.json", rules.Checked)
    assert checked.rejected == []
    assert checked.blocked == 1


def test_a_refused_reply_takes_its_records_with_it(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.setattr(rules, "ROUND", tmp_path)
    monkeypatch.setattr(rules, "INBOX", tmp_path / "inbox")
    rules.write_json(tmp_path / "manifest.json", MANIFEST)
    rules.write_json(tmp_path / "manager.json", {"wrong": 1})
    for name in (*MANIFEST.files, None):
        record(tmp_path / "guard", name)
    assert script.main([]) == 1
    assert "wrong format" in capsys.readouterr().out
    assert script.main([]) == 1
    assert "manager.json is missing" in capsys.readouterr().out
    rules.write_json(tmp_path / "manager.json", reply())
    assert script.main([]) == 1
    assert "did not read" in capsys.readouterr().out
    for name in MANIFEST.files:
        path = tmp_path / "guard" / f"again-{name}"
        time = (MANIFEST.collected + timedelta(seconds=9)).isoformat()
        rules.write_json(path, {"time": time, "allowed": name})
    assert script.main([]) == 0
    assert rules.read_model(tmp_path / "checked.json", rules.Checked).blocked == 1


@pytest.mark.parametrize("old", [False, True])
def test_a_reply_without_a_record_of_this_round_is_refused_before_it_is_read(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, capsys: pytest.CaptureFixture[str], old: bool
) -> None:
    monkeypatch.setattr(rules, "ROUND", tmp_path)
    monkeypatch.setattr(rules, "INBOX", tmp_path / "inbox")
    (tmp_path / "inbox").mkdir()
    rules.write_json(tmp_path / "manifest.json", MANIFEST)
    rules.write_json(tmp_path / "manager.json", reply())
    if old:
        for name in MANIFEST.files:
            record(tmp_path / "guard", name, seconds=-1)

    def never(path: Path) -> None:
        raise AssertionError("The reply was read.")

    read = rules.read_reply
    monkeypatch.setattr(
        rules, "read_reply", lambda path: never(path) if path.name == "manager.json" else read(path)
    )
    for arguments in ([], ["--dry-run"]):
        assert script.main(arguments) == 1
        printed = capsys.readouterr().out
        assert "The guard did not run" in printed
        assert "accept the question about trust" in printed
    assert not (tmp_path / "checked.json").exists()
    assert (tmp_path / "inbox").exists()


def test_every_file_of_the_round_needs_a_record(tmp_path: Path) -> None:
    folder = tmp_path / "guard"
    record(folder, "items-02.json", seconds=-1)
    record(folder, "items-01.json")
    record(folder, None)
    with pytest.raises(RoundError, match=r"did not read items-02\.json.*blocked 1 other"):
        blocked(tmp_path)
    record(folder, "items-02.json")
    assert blocked(tmp_path) == 1


@pytest.mark.parametrize("text", ["", "[]", '{"time": 1, "allowed": null}', '{"allowed": null}'])
def test_a_damaged_record_stops_the_round(tmp_path: Path, text: str) -> None:
    for name in MANIFEST.files:
        record(tmp_path / "guard", name)
    (tmp_path / "guard" / "damaged.json").write_text(text, encoding="utf-8")
    with pytest.raises(RoundError):
        blocked(tmp_path)


def test_originals_that_stay_stop_the_round(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.setattr(rules, "ROUND", tmp_path)
    monkeypatch.setattr(rules, "INBOX", tmp_path / "inbox")
    (tmp_path / "inbox").mkdir()
    rules.write_json(tmp_path / "manifest.json", MANIFEST)
    rules.write_json(tmp_path / "manager.json", reply())
    for name in MANIFEST.files:
        record(tmp_path / "guard", name)
    monkeypatch.setattr(rules.shutil, "rmtree", lambda path, ignore_errors: None)
    assert script.main([]) == 1
    assert "could not be deleted" in capsys.readouterr().out
    assert not (tmp_path / "checked.json").exists()
