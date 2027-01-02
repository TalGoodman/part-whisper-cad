"""The few things that a round does on GitHub, through the tool `gh`.

Texts go to `gh` through standard input, never as a part of a command. Nothing here deletes an
issue, blocks a person or adds the label "approved".
"""

from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
from collections.abc import Sequence
from typing import Any

from feedback.rules import OWNER, REPOSITORY

HANDLED = "handled"
SPAM = "spam"
NEEDS_OWNER = "needs-owner"
APPROVED = "approved"

LABELS = {
    "problem": ("c2410c", "Something does not work"),
    "idea": ("1d76db", "Something that could be better or new"),
    "question": ("6f42c1", "Somebody wants to know something"),
    "praise": ("0e8a16", "Somebody likes something"),
    "unclear": ("8a94a3", "Nobody can tell yet what is meant"),
    SPAM: ("3b3f46", "Advertising or nonsense. Remove this label if it is a mistake"),
    HANDLED: ("bfd4f2", "A feedback round has dealt with this. It is not read again"),
    "fix-planned": ("fbca04", "Will be fixed once a test shows the problem"),
    "roadmap": ("5319e7", "Noted for a later version"),
    NEEDS_OWNER: ("d93f0b", "A question to the owner of the project"),
    APPROVED: ("0e8a16", "Counts only when the owner adds it"),
}
"""The names, colors and descriptions. `python -m feedback.labels` creates the missing ones."""

NEVER_ADDED = {APPROVED}


class GitHubError(RuntimeError):
    """A call did not work. The message holds no answer and no output of `gh`."""


class GitHub:
    def __init__(self, command: Sequence[str] = ("gh",)) -> None:
        self.command = [shutil.which(command[0]) or command[0], *command[1:]]

    def call(self, method: str, path: str, body: object = None, pages: bool = False) -> Any:
        arguments = ["api", "--method", method, f"repos/{REPOSITORY}/{path}"]
        arguments += ["--paginate", "--slurp"] if pages else []
        arguments += ["--input", "-"] if body is not None else []
        try:
            done = subprocess.run(  # noqa: S603
                [*self.command, *arguments],
                input=None if body is None else json.dumps(body),
                capture_output=True,
                encoding="utf-8",
                errors="replace",
                timeout=120,
                check=False,
                env={**os.environ, "GH_PROMPT_DISABLED": "1", "NO_COLOR": "1"},
            )
        except (OSError, subprocess.TimeoutExpired):
            raise GitHubError(
                f"gh could not be started or took too long: {method} {path}"
            ) from None
        if done.returncode:
            status = re.search(r"HTTP (\d{3})", done.stderr)
            reason = f"status {status[1]}" if status else f"exit code {done.returncode}"
            raise GitHubError(f"GitHub refused {method} {path} ({reason})")
        if not done.stdout.strip():
            return None
        try:
            answer = json.loads(done.stdout)
        except ValueError:
            raise GitHubError(f"GitHub sent no JSON for {method} {path}") from None
        return [entry for page in answer for entry in page] if pages else answer

    # Reading

    def new_issues(self) -> list[dict[str, Any]]:
        """Open issues by other people that no round has dealt with, oldest first."""
        found = self.call(
            "GET", "issues?state=open&sort=created&direction=asc&per_page=100", pages=True
        )
        return [issue for issue in found if is_new(issue)]

    def issue(self, number: int) -> dict[str, Any]:
        return self.call("GET", f"issues/{number}")

    def events(self, number: int) -> list[dict[str, Any]]:
        return self.call("GET", f"issues/{number}/events?per_page=100", pages=True)

    def comments(self, number: int) -> list[dict[str, Any]]:
        return self.call("GET", f"issues/{number}/comments?per_page=100", pages=True)

    def owner_questions(self) -> list[dict[str, Any]]:
        """Issues that a round has written for the owner. Those of other people don't count."""
        found = self.call("GET", f"issues?state=all&labels={NEEDS_OWNER}&per_page=100", pages=True)
        return [issue for issue in found if "pull_request" not in issue and author(issue) == OWNER]

    def planned_fixes(self) -> list[int]:
        """Open issues that a round has promised to fix, oldest first."""
        found = self.call(
            "GET", "issues?state=open&labels=fix-planned&direction=asc&per_page=100", pages=True
        )
        return [issue["number"] for issue in found if "pull_request" not in issue]

    def label_names(self) -> set[str]:
        return {
            label["name"].lower() for label in self.call("GET", "labels?per_page=100", pages=True)
        }

    # Changing

    def add_labels(self, number: int, names: list[str]) -> None:
        if NEVER_ADDED & set(names) or not set(names) <= set(LABELS):
            raise GitHubError("A script may not add this label.")
        self.call("POST", f"issues/{number}/labels", {"labels": names})

    def comment(self, number: int, text: str) -> None:
        self.call("POST", f"issues/{number}/comments", {"body": text})

    def close_as_spam(self, number: int) -> None:
        self.call("PATCH", f"issues/{number}", {"state": "closed", "state_reason": "not_planned"})

    def lock_as_spam(self, number: int) -> None:
        self.call("PUT", f"issues/{number}/lock", {"lock_reason": "spam"})

    def ask_owner(self, title: str, text: str) -> int:
        body = {"title": title, "body": text, "labels": [NEEDS_OWNER]}
        return int(self.call("POST", "issues", body)["number"])

    def create_label(self, name: str) -> None:
        color, description = LABELS[name]
        self.call("POST", "labels", {"name": name, "color": color, "description": description})


def author(issue: dict[str, Any]) -> str:
    return (issue.get("user") or {}).get("login", "")


def labels(issue: dict[str, Any]) -> set[str]:
    return {label["name"].lower() for label in issue.get("labels", [])}


def is_new(issue: dict[str, Any]) -> bool:
    """A single rule for collecting and for acting, so that nothing is handled twice."""
    return (
        "pull_request" not in issue
        and issue["state"] == "open"
        and author(issue) != OWNER
        and (issue.get("user") or {}).get("type") != "Bot"
        and not labels(issue) & {HANDLED, NEEDS_OWNER}
    )


def spam_label_was_removed(events: list[dict[str, Any]]) -> bool:
    """Then a person has said that it is no spam, and no script marks it again."""
    return any(
        event.get("event") == "unlabeled" and event["label"]["name"].lower() == SPAM
        for event in events
    )


def is_approved(issue: dict[str, Any], events: list[dict[str, Any]]) -> bool:
    """Only when the label is there now, and the event log says that the owner added it last."""
    added = [
        (event.get("actor") or {}).get("login")
        for event in events
        if event.get("event") == "labeled" and event["label"]["name"].lower() == APPROVED
    ]
    return APPROVED in labels(issue) and bool(added) and added[-1] == OWNER
