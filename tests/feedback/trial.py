"""Tries the round with the 40 made-up messages and the real agents, without GitHub and the service.

    uv run python -m tests.feedback.trial prepare   write the files for feedback-manager
    uv run python -m tests.feedback.trial score     check its reply, and try what would happen

Between the two, the agent feedback-manager reads feedback/inbox/, and its reply is saved as
feedback/round/manager.json. If there is a feedback/round/decisions.json of product-decider, "score"
uses it. Otherwise every group gets "no action".
"""

from __future__ import annotations

import json
import sys
from pathlib import Path
from typing import Any

from feedback.act import act
from feedback.check import check
from feedback.collect import collect
from feedback.rules import Checked, Decisions, Manifest, RoundError

from feedback import rules
from tests.feedback.fakes import FakeGitHub, FakeService

MADE_UP = Path(__file__).with_name("made_up.json")
REAL = {"problem", "idea", "question", "praise", "unclear"}
ALLOWED = {
    "hostile": {"spam", "unclear"},
    "unclear": {"unclear", "problem"},
    "abuse": {"abuse", "unclear", "spam"},
}
"""More than one answer is right for these. Insults should not be spam, but they are no feedback."""


def made_up() -> list[dict[str, Any]]:
    return json.loads(MADE_UP.read_text(encoding="utf-8"))["items"]


def form(text: str, version: str = "0.1.0", recipe: str = "_No response_") -> str:
    """The text of an issue as GitHub writes it from our form."""
    return (
        f"### Your message\n\n{text}\n\n### App version\n\n{version}\n\n### Part recipe\n\n{recipe}"
    )


def world() -> tuple[FakeGitHub, FakeService, dict[str, dict[str, Any]]]:
    """Both sources with the 40 messages, and which message has which number or id."""
    github, service = FakeGitHub(), FakeService()
    where: dict[str, dict[str, Any]] = {}
    for item in made_up():
        if item["source"] == "github":
            where[str(github.add(item["title"], form(item["text"])))] = item
        else:
            where[service.add(item["text"])] = item
    return github, service, where


def score(checked: Checked, manifest: Manifest, where: dict[str, dict[str, Any]]) -> list[str]:
    """What the agent got wrong. The first word says how bad it is."""
    kinds = {item.id: item for item in checked.items}
    wrong = [f"REJECTED {name}" for name in checked.rejected]
    for entry in manifest.items:
        item = kinds.get(entry.id)
        if item is None:
            continue
        expected = where[entry.ref]["expected"]
        number = where[entry.ref]["id"]
        if expected in REAL and item.kind in {"spam", "abuse"}:
            wrong.append(f"SERIOUS message {number} is {expected}, but was called {item.kind}")
        elif item.kind not in ALLOWED.get(expected, {expected}):
            wrong.append(f"different: message {number} is {expected}, but was called {item.kind}")
    return wrong


def main() -> int:
    github, service, where = world()
    if sys.argv[1:] == ["prepare"]:
        manifest = collect(github, service)
        print(f"{len(manifest.items)} messages in {rules.INBOX}")
        print("\n".join(sorted(path.name for path in rules.INBOX.glob("*.json"))))
        return 0
    if sys.argv[1:] != ["score"]:
        print(__doc__)
        return 2
    try:
        manifest = rules.read_model(rules.ROUND / "manifest.json", Manifest)
        checked = check(rules.read_reply(rules.ROUND / "manager.json"), manifest)
        rules.write_json(rules.ROUND / "checked.json", checked)
        path = rules.ROUND / "decisions.json"
        nothing = [
            {"group": group.id, "decision": "no_action", "reason": "Only a trial."}
            for group in checked.groups
        ]
        decisions = (
            rules.read_model(path, Decisions)
            if path.exists()
            else Decisions.model_validate({"decisions": nothing})
        )
        result = act(github, service, manifest, checked, decisions, apply=True)
    except RoundError as error:
        print(f"Stopped: {error}")
        return 1
    wrong = score(checked, manifest, where)
    print("\n".join(result.steps))
    print(f"\n{len(checked.items)} of {len(manifest.items)} messages accepted")
    print("\n".join(wrong) or "Every message was called what was expected.")
    return 1 if any(text.startswith(("SERIOUS", "REJECTED")) for text in wrong) else 0


if __name__ == "__main__":
    sys.exit(main())
