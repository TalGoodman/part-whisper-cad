"""Step 5 of a round: set labels, answer with a fixed text, close spam, and ask the owner.

    uv run python -m feedback.act           print what it would do, and change nothing
    uv run python -m feedback.act --apply   do it, and write the entry in docs/feedback/LOG.md

It reads manifest.json, checked.json and decisions.json in feedback/round/. Every step comes from
the fixed tables below. No text of an agent reaches a user: only the questions to the owner and the
log hold cleaned sentences. An item that changed or was handled in the meantime is left alone.
"""

from __future__ import annotations

import argparse
import hashlib
import os
import re
import sys
from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from feedback import approved, rules, service_client
from feedback.check import blocked_calls, checked_reply, require_reply
from feedback.collect import fingerprint
from feedback.github import (
    HANDLED,
    SPAM,
    GitHub,
    GitHubError,
    author,
    is_new,
    spam_label_was_removed,
)
from feedback.rules import (
    Checked,
    CheckedItem,
    Decision,
    Decisions,
    Entry,
    Group,
    Manifest,
    RoundError,
    Source,
)
from feedback.service_client import Service, ServiceError

MARK = "<!-- part-whisper-feedback -->"
QUESTION_MARK = re.compile(r"<!-- part-whisper-question ([0-9a-f ]+) -->\s*$")
ANSWER_ONLY = {"question": "question", "praise": "thanks", "unclear": "unclear"}
ANSWERS = {
    "fix_now": "fix-planned",
    "ask_owner": "owner-decides",
    "roadmap": "roadmap",
    "no_action": "no-change",
}
"""The file in .github/feedback-replies/ for each decision"""
IDEAS = "## Ideas from feedback"
DECISION_LABELS = {"fix_now": "fix-planned", "roadmap": "roadmap"}


@dataclass
class Step:
    text: str
    do: Callable[[], object]


@dataclass
class Result:
    """What one run did, or would do."""

    steps: list[str] = field(default_factory=list)
    skipped: list[str] = field(default_factory=list)
    failed: list[str] = field(default_factory=list)
    spam: list[str] = field(default_factory=list)
    questions: dict[str, str] = field(default_factory=dict)
    blocked: int = 0
    """How many calls of product-decider the guard blocked"""
    done: list[str] = field(default_factory=list)
    at_work: str | None = None


@dataclass
class Files:
    """What a round writes in the repo, apart from the log."""

    questions: Path
    roadmap: Path


@dataclass
class Plan:
    """What happens with one message."""

    kind: str
    confidence: float
    decision: str | None
    """None for spam, abuse and messages without content"""


def answer_name(plan: Plan) -> str | None:
    if plan.kind == "abuse":
        return None
    if plan.kind == SPAM:
        return SPAM
    if plan.kind in {"praise", "unclear"} and plan.decision in {None, "answer_only", "no_action"}:
        return ANSWER_ONLY[plan.kind]
    if plan.decision == "answer_only":
        return ANSWER_ONLY.get(plan.kind, "question")
    return ANSWERS[plan.decision or "no_action"]


def answer_text(name: str) -> str:
    text = (rules.REPLIES / f"{name}.md").read_text(encoding="utf-8").strip()
    return f"{text}\n\n{MARK}"


def label_names(plan: Plan) -> list[str]:
    names = [] if plan.kind == "abuse" else [plan.kind]
    if label := DECISION_LABELS.get(plan.decision or ""):
        names.append(label)
    return names


def read_decisions(decisions: Decisions, checked: Checked) -> dict[str, Decision]:
    """One decision for every group, within the limits. Anything else stops the round."""
    groups = {group.id: group for group in checked.groups}
    found = {decision.group: decision for decision in decisions.decisions}
    if len(found) != len(decisions.decisions) or set(found) != set(groups):
        raise RoundError("There must be exactly one decision for every group.")
    for number, decision in enumerate(decisions.decisions, 1):
        group = groups[decision.group]
        if decision.decision == "fix_now" and group.kind != "problem":
            raise RoundError(f"Decision {number}: only a problem can be fixed without the owner.")
        if decision.decision == "fix_now" and group.area in rules.OWNER_AREAS:
            raise RoundError(f"Decision {number}: the area {group.area} always needs the owner.")
        if (decision.decision == "ask_owner") != (decision.question is not None):
            raise RoundError(f"Decision {number}: a question belongs to ask_owner, and only there.")
    fixes = max(0, rules.MAX_FIXES - len(checked.planned))
    for choice, limit in (("fix_now", fixes), ("ask_owner", rules.MAX_QUESTIONS)):
        if sum(decision.decision == choice for decision in found.values()) > limit:
            raise RoundError(f"More than {limit} times {choice} in this round.")
    return found


def make_plans(
    manifest: Manifest, checked: Checked, decisions: dict[str, Decision]
) -> list[tuple[Source, Plan]]:
    """Every message with its copies. Rejected ones are not in it, so they stay new."""
    choice = {
        name: decisions[group.id].decision for group in checked.groups for name in group.items
    }
    items = {item.id: item for item in checked.items}
    plans: list[tuple[Source, Plan]] = []
    for entry in manifest.items:
        if item := items.get(entry.id):
            plan = Plan(item.kind, item.confidence, choice.get(item.id))
            plans += [(source, plan) for source in [entry, *entry.copies]]
    return plans + [(source, Plan("unclear", 0, None)) for source in manifest.empty]


def name_of(source: Source) -> str:
    return f"#{source.ref}" if source.source == "github" else "an anonymous message"


def issue_steps(github: GitHub, source: Source, plan: Plan) -> tuple[list[Step], str | None]:
    """The steps for one issue as it is right now, or the reason to leave it alone."""
    number = int(source.ref)
    issue = github.issue(number)
    if not is_new(issue):
        return [], "was handled or closed in the meantime"
    if fingerprint(issue) != source.fingerprint:
        return [], "was changed in the meantime, and is read again in the next round"

    steps = []
    answer = answer_name(plan)
    spam = plan.kind == SPAM and plan.confidence >= rules.SURE
    if plan.kind == SPAM and (not spam or spam_label_was_removed(github.events(number))):
        # A person has removed the label before, or nobody can be sure.
        spam, answer, names = False, "unclear", ["unclear"]
    else:
        names = label_names(plan)
    answered = any(
        author(comment) == rules.OWNER and MARK in (comment.get("body") or "")
        for comment in github.comments(number)
    )
    if names:
        steps.append(Step(f"label {', '.join(names)}", lambda: github.add_labels(number, names)))
    if answer and not answered:
        text = answer_text(answer)
        steps.append(Step(f"answer with {answer}.md", lambda: github.comment(number, text)))
    if spam:
        steps.append(Step("lock", lambda: github.lock_as_spam(number)))
        steps.append(Step("close as spam", lambda: github.close_as_spam(number)))
    # A closed or handled issue is not read again. These two come last, so that a stop in the middle
    # only repeats this issue.
    steps.append(Step(f"label {HANDLED}", lambda: github.add_labels(number, [HANDLED])))
    return steps, None


def message_steps(service: Service, source: Source, plan: Plan) -> list[Step]:
    if plan.kind == SPAM and plan.confidence >= rules.SURE:
        return [Step("delete", lambda: service.delete(source.ref))]
    return [Step("mark as handled", lambda: service.mark_handled(source.ref))]


def message_codes(group: Group, manifest: Manifest) -> set[str]:
    """One short code per message. It finds an earlier question about the same message, also when
    the groups are different in a later round."""
    return {
        hashlib.sha256(f"{entry.source}:{entry.ref}".encode()).hexdigest()[:16]
        for entry in manifest.items
        if entry.id in group.items
    }


def read_codes(question: dict[str, Any]) -> set[str]:
    found = QUESTION_MARK.search(question.get("body") or "")
    return set(found[1].split()) if found else set()


def asked_by(group: Group, entries: dict[str, Entry]) -> str:
    sources = [source for name in group.items for source in [entries[name], *entries[name].copies]]
    issues = [name_of(source) for source in sources if source.source == "github"]
    anonymous = len(sources) - len(issues)
    parts = issues + ([f"{anonymous} anonymous"] if anonymous else [])
    return ", ".join(parts)


def question_text(decision: Decision, group: Group, manifest: Manifest) -> tuple[str, str]:
    question = decision.question
    if question is None:
        raise RoundError("A question to the owner is missing.")
    title = rules.clean_summary(question.title)
    text = (
        f"{rules.clean_summary(question.text)}\n\n"
        f"**Recommendation:** {rules.clean_summary(question.recommendation)}\n\n"
        f"Asked by: {asked_by(group, {entry.id: entry for entry in manifest.items})}\n\n"
        "To agree, add the label `approved`. To decline, close this issue.\n\n"
        f"<!-- part-whisper-question {' '.join(sorted(message_codes(group, manifest)))} -->"
    )
    return title, text


def ask_owner(
    github: GitHub,
    manifest: Manifest,
    checked: Checked,
    decisions: dict[str, Decision],
    apply: bool,
    result: Result,
    files: Files | None,
    save: Callable[[Result], object],
) -> set[str]:
    """Writes the questions first. Returns the items whose question could not be written."""
    groups = [group for group in checked.groups if decisions[group.id].decision == "ask_owner"]
    if not groups:
        return set()
    if files:
        # Before the first question, because one without a code could never be worked on.
        approved.read_codes(files.questions)
    earlier = github.owner_questions()
    waiting: set[str] = set()
    for group in groups:
        title, text = question_text(decisions[group.id], group, manifest)
        codes = message_codes(group, manifest)
        known = next((one["number"] for one in earlier if codes & read_codes(one)), None)
        if known:
            result.questions[group.id] = f"#{known}"
            continue
        result.steps.append(f"{group.id}: write a question to the owner: {title}")
        if apply:
            result.at_work = f"the question about {group.id}"
            save(result)
            try:
                number = github.ask_owner(title, text)
                result.questions[group.id] = f"#{number}"
                if files:
                    approved.remember(files.questions, number, title, text)
            except GitHubError as error:
                result.failed.append(f"{group.id}: {error}")
                waiting |= set(group.items)
    return waiting


def add_to_roadmap(
    manifest: Manifest,
    checked: Checked,
    decisions: dict[str, Decision],
    apply: bool,
    result: Result,
    files: Files | None,
) -> set[str]:
    """One line for each idea, before its answer goes out. Returns the items whose line could not be
    written. They get no answer and stay new."""
    waiting: set[str] = set()
    entries = {entry.id: entry for entry in manifest.items}
    for group in checked.groups:
        if decisions[group.id].decision != "roadmap":
            continue
        summary = rules.clean_summary(group.summary)
        result.steps.append(f"{group.id}: add to ROADMAP.md: {summary}")
        if not apply or files is None:
            continue
        try:
            text = files.roadmap.read_text(encoding="utf-8").rstrip()
            codes = sorted(message_codes(group, manifest))
            if any(code in text for code in codes):
                continue
            if IDEAS not in text:
                text += f"\n\n{IDEAS}\n\nNot planned yet. The newest idea is at the bottom.\n"
            names = ", ".join(link(name) for name in asked_by(group, entries).split(", "))
            line = f"- {summary} ({names}, {manifest.day}) <!-- {' '.join(codes)} -->"
            replace_text(files.roadmap, f"{text}\n{line}\n")
        except OSError:
            result.failed.append(f"{group.id}: ROADMAP.md could not be written")
            waiting |= set(group.items)
    return waiting


def read_all(path: Path, manifest: Manifest, checked: Checked) -> Decisions:
    """The reply of product-decider, after every check that needs only the reply."""
    raw = rules.read_reply(path)
    rules.refuse_private("product-decider", raw)
    decisions = rules.read_model(path, Decisions)
    refuse_private_texts(manifest, checked, decisions, read_decisions(decisions, checked))
    return decisions


def refuse_private_texts(
    manifest: Manifest, checked: Checked, decisions: Decisions, chosen: dict[str, Decision]
) -> None:
    """Before the first change: the texts as the agents wrote them, and as they will be public."""
    rules.refuse_private("feedback-manager", [one.summary for one in checked.groups])
    rules.refuse_private("product-decider", decisions.model_dump())
    rules.refuse_private(
        "product-decider", [rules.clean_summary(one.reason) for one in decisions.decisions]
    )
    for group in checked.groups:
        if chosen[group.id].question:
            title, text = question_text(chosen[group.id], group, manifest)
            rules.refuse_private("product-decider", [title, text])


def act(
    github: GitHub,
    service: Service | None,
    manifest: Manifest,
    checked: Checked,
    decisions: Decisions,
    apply: bool = False,
    files: Files | None = None,
    save: Callable[[Result], object] = lambda result: None,
) -> Result:
    """Without `apply` it only reads. One failure does not stop the other items. `save` is called
    before every change that can't be taken back, so that the log is true after any stop."""
    chosen = read_decisions(decisions, checked)
    if any(item.id not in {entry.id for entry in manifest.items} for item in checked.items):
        raise RoundError("checked.json belongs to another round.")
    refuse_private_texts(manifest, checked, decisions, chosen)
    result = Result()
    waiting = ask_owner(github, manifest, checked, chosen, apply, result, files, save)
    waiting |= add_to_roadmap(manifest, checked, chosen, apply, result, files)
    held = {
        (source.source, source.ref)
        for entry in manifest.items
        if entry.id in waiting
        for source in [entry, *entry.copies]
    }
    for source, plan in make_plans(manifest, checked, chosen):
        name = name_of(source)
        if (source.source, source.ref) in held:
            result.skipped.append(f"{name}: the question or the line in ROADMAP.md comes first")
            continue
        try:
            reason = None
            if source.source == "github":
                steps, reason = issue_steps(github, source, plan)
            elif service:
                steps = message_steps(service, source, plan)
            else:
                steps, reason = [], "the service is not live"
            if reason:
                result.skipped.append(f"{name}: {reason}")
                continue
            spam = any(step.text in {"close as spam", "delete"} for step in steps)
            if apply:
                result.at_work = name
                save(result)
            for number, step in enumerate(steps):
                result.steps.append(f"{name}: {step.text}")
                if apply:
                    step.do()
                if spam and number == 0:
                    # From here on something was done to it, also if a later step fails.
                    result.spam.append(name)
                    save(result)
            result.done.append(name)
        except (GitHubError, ServiceError) as error:
            result.failed.append(f"{name}: {error}")
    return result


# The log and the roadmap


def replace_text(path: Path, text: str) -> None:
    """All or nothing, also when the program ends in the middle."""
    new = path.with_name(f"{path.name}.new")
    new.write_text(text, encoding="utf-8", newline="\n")
    os.replace(new, path)


def link(name: str) -> str:
    if not name.startswith("#"):
        return name
    return f"[{name}](https://github.com/{rules.REPOSITORY}/issues/{name[1:]})"


def count_kind(items: list[CheckedItem], kind: str) -> int:
    return sum(1 + item.copies for item in items if item.kind == kind)


def log_entry(
    manifest: Manifest,
    checked: Checked,
    decisions: Decisions,
    result: Result,
    finished: bool = True,
) -> str:
    """Numbers, conclusions, decisions and links. It holds no original text and no name."""
    entries = {entry.id: entry for entry in manifest.items}
    chosen = {decision.group: decision for decision in decisions.decisions}
    spam = [link(name) for name in result.spam if name.startswith("#")]
    hidden = len(result.spam) - len(spam)
    spam += [f"{hidden} anonymous"] if hidden else []
    numbers = [
        f"{len(manifest.items)} messages",
        f"{sum(len(entry.copies) for entry in manifest.items)} copies",
        f"{len(manifest.empty)} without content",
        f"{len(checked.rejected)} left for the next round",
        f"{count_kind(checked.items, 'abuse')} insults",
        f"{checked.blocked or 0} blocked tries of feedback-manager",
        f"{result.blocked} of product-decider",
    ]
    lines = [
        f"## {manifest.day}",
        "",
        f"- Numbers: {', '.join(numbers)}",
        f"- Spam: {len(result.spam)}{' (' + ', '.join(spam) + ')' if spam else ''}",
    ]
    for group in checked.groups:
        decision = chosen[group.id]
        names = ", ".join(link(name) for name in asked_by(group, entries).split(", "))
        question = result.questions.get(group.id)
        lines.append(
            f"- {group.kind}, {group.area}, {group.severity}: {group.summary} "
            f"Decision: {decision.decision.replace('_', ' ')}"
            f"{', ' + link(question) if question else ''}. "
            f"{rules.clean_summary(decision.reason)} From: {names}"
        )
    lines += [f"- Not done: {text}" for text in [*result.failed, *result.skipped]]
    if not finished:
        lines.append(
            f"- This round stopped in the middle, at {link(result.at_work or 'the start')}. Only "
            f"these were finished: {', '.join(map(link, result.done)) or 'none'}. The decisions "
            "above were the plan."
        )
    return "\n".join(lines) + "\n"


def main(arguments: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Act on the decisions of a round.")
    choice = parser.add_mutually_exclusive_group()
    choice.add_argument("--dry-run", action="store_true", help="change nothing (the default)")
    choice.add_argument("--apply", action="store_true", help="do it")
    options = parser.parse_args(arguments)
    try:
        manifest = rules.read_model(rules.ROUND / "manifest.json", Manifest)
        nothing = not manifest.items
        checked = (
            Checked(
                day=manifest.day,
                time=manifest.collected,
                items=[],
                groups=[],
                rejected=[],
                asked=[],
                planned=manifest.planned,
                blocked=0,
            )
            if nothing
            else rules.read_model(rules.ROUND / "checked.json", Checked)
        )
        if checked.blocked is None:
            raise RoundError("checked.json is from a trial without the guard. It can't be used.")
        needed = ["checked.json"] if checked.groups else []
        if needed:
            require_reply("decisions.json")
        blocked = blocked_calls(rules.ROUND, "product-decider", checked.time, needed)
        print(f"Blocked tries of product-decider to do something else: {blocked}")
        decisions = Decisions(decisions=[])
        if needed:
            decisions = checked_reply(
                "decisions.json", "product-decider", lambda path: read_all(path, manifest, checked)
            )
        service = service_client.connect()
        before = rules.LOG.read_text(encoding="utf-8").rstrip()

        def save(result: Result, finished: bool = False) -> None:
            result.blocked = blocked
            entry = log_entry(manifest, checked, decisions, result, finished)
            replace_text(rules.LOG, f"{before}\n\n{entry}")

        files = Files(rules.QUESTIONS, rules.ROADMAP)
        result = act(GitHub(), service, manifest, checked, decisions, options.apply, files, save)
        if options.apply:
            save(result, finished=True)
    except OSError:
        print("Stopped: a file of the round could not be written. The log says what was done.")
        return 1
    except (RoundError, GitHubError, ServiceError) as error:
        print(f"Stopped: {error}")
        return 1
    print("Done:" if options.apply else "Dry run, nothing was changed. It would do this:")
    print("\n".join(f"  {step}" for step in result.steps) or "  nothing")
    for title, found in (("Left alone", result.skipped), ("Failed", result.failed)):
        if found:
            print(f"{title}:\n" + "\n".join(f"  {text}" for text in found))
    if options.apply:
        print(f"Written to {rules.LOG.relative_to(rules.ROOT).as_posix()}")
    return 1 if result.failed else 0


if __name__ == "__main__":
    sys.exit(main())
