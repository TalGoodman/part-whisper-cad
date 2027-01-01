"""Step 3 of a round: check what feedback-manager returned, before anyone else reads it.

    uv run python -m feedback.check             write checked.json, and delete the original texts
    uv run python -m feedback.check --dry-run   only check, and write nothing

It reads feedback/round/manager.json, but only after the records of feedback/guard.py show that the
guard watched feedback-manager. It never prints a text of the reply, only ids and places.
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path
from typing import Any

from pydantic import BaseModel, ConfigDict, ValidationError

from feedback import rules
from feedback.rules import (
    Checked,
    CheckedItem,
    Group,
    GuardRecord,
    Item,
    Judgement,
    Manifest,
    RoundError,
)

NOT_SHOWN = "Not shown."
NO_GUARD = (
    "The guard did not run. Claude Code skips it, without a message, when nobody has trusted this "
    "folder. The reply is not used. Do not start feedback-manager again. The owner has to open "
    "Claude Code once in this folder and accept the question about trust. Then start a new round."
)


class ManagerReply(BaseModel):
    """The outer form only. Each item is checked alone, so one bad item can't stop the others."""

    model_config = ConfigDict(extra="forbid")

    items: list[Any]
    groups: list[Any]


def careful[Kind: Judgement](judgement: Kind) -> Kind:
    """Without enough confidence, nothing is called spam or abuse."""
    if judgement.kind in {"spam", "abuse"} and judgement.confidence < rules.SURE:
        return judgement.model_copy(update={"kind": "unclear"})
    return judgement


def read_items(reply: ManagerReply, known: set[str]) -> dict[str, Item]:
    """The items in the right format. The others are left out, and stay new for the next round."""
    good: dict[str, Item] = {}
    twice: set[str] = set()
    for raw in reply.items:
        try:
            item = Item.model_validate(raw)
        except ValidationError:
            continue
        summary = rules.clean_summary(item.summary)
        wrong_copy = item.duplicate_of is not None and (
            item.duplicate_of not in known or item.duplicate_of == item.id
        )
        if item.id not in known or wrong_copy or not rules.says_something(summary):
            continue
        if item.id in good:
            twice.add(item.id)
        good[item.id] = careful(item.model_copy(update={"summary": summary}))
    return {name: item for name, item in good.items() if name not in twice}


def read_groups(reply: ManagerReply, known: set[str], items: dict[str, Item]) -> list[Group]:
    """Every useful item belongs to exactly one group. A mistake here stops the round, because a
    conclusion could then belong to the wrong messages."""
    useful = {name for name, item in items.items() if item.kind not in {"spam", "abuse"}}
    groups: list[Group] = []
    used: set[str] = set()
    for number, raw in enumerate(reply.groups, 1):
        try:
            group = Group.model_validate(raw)
        except ValidationError as error:
            raise RoundError(f"Group {number} is wrong: {rules.where(error)}") from None
        if group.id in {other.id for other in groups}:
            raise RoundError(f"Group {number} has the id of another group.")
        if not set(group.items) <= known:
            raise RoundError(f"Group {number} has an item that does not exist.")
        if len(set(group.items)) != len(group.items) or used & set(group.items):
            raise RoundError(f"Group {number} has an item twice, or one of another group.")
        used |= set(group.items)
        summary = rules.clean_summary(group.summary)
        if not rules.says_something(summary):
            raise RoundError(f"The summary of group {number} is empty after cleaning.")
        left = [name for name in group.items if name in useful]
        if left:
            group = careful(group.model_copy(update={"items": left, "summary": summary}))
            if group.kind in {"spam", "abuse"}:
                group = group.model_copy(update={"kind": "unclear"})
            groups.append(group)
    if missing := useful - used:
        raise RoundError(f"Without a group: {', '.join(sorted(missing))}")
    return groups


def blocked_calls(folder: Path, manifest: Manifest) -> int:
    """How many calls the guard blocked. Stops unless the guard let feedback-manager read every file
    of this round, because without the guard the agent could have read and passed on anything."""
    if not manifest.files:
        return 0
    records = [rules.read_model(path, GuardRecord) for path in folder.glob("*.json")]
    records = [record for record in records if record.time >= manifest.collected]
    if not records:
        raise RoundError(NO_GUARD)
    blocked = sum(record.allowed is None for record in records)
    if missing := set(manifest.files) - {record.allowed for record in records}:
        raise RoundError(
            f"feedback-manager did not read {', '.join(sorted(missing))}. Its reply is not used. "
            f"The guard did run, and blocked {blocked} other calls."
        )
    return blocked


def check(reply: Any, manifest: Manifest, blocked: int | None = None) -> Checked:
    """`blocked` comes from blocked_calls. Without it, feedback.act does not accept the result."""
    try:
        outer = ManagerReply.model_validate(reply)
    except ValidationError as error:
        raise RoundError(f"The reply has the wrong format: {rules.where(error)}") from None
    entries = {entry.id: entry for entry in manifest.items}
    items = read_items(outer, set(entries))
    groups = read_groups(outer, set(entries), items)
    checked = []
    for name, entry in entries.items():
        if item := items.get(name):
            hidden = item.kind in {"spam", "abuse"}
            checked.append(
                CheckedItem(
                    **item.model_dump(exclude={"summary"}),
                    summary=NOT_SHOWN if hidden else item.summary,
                    source=entry.source,
                    version=entry.version,
                    with_recipe=entry.with_recipe,
                    copies=len(entry.copies),
                )
            )
    return Checked(
        day=manifest.day,
        items=checked,
        groups=groups,
        rejected=[name for name in entries if name not in items],
        asked=manifest.asked,
        blocked=blocked,
    )


def main(arguments: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Check the reply of feedback-manager.")
    parser.add_argument("--dry-run", action="store_true", help="only check, write nothing")
    options = parser.parse_args(arguments)
    try:
        manifest = rules.read_model(rules.ROUND / "manifest.json", Manifest)
        blocked = blocked_calls(rules.ROUND / rules.GUARD, manifest)
        print(f"Blocked tries of feedback-manager to do something else: {blocked}")
        checked = check(rules.read_reply(rules.ROUND / "manager.json"), manifest, blocked)
        if not options.dry_run:
            # First the originals, which nobody needs any more. Without checked.json the round can't
            # go on, so product-decider never runs while they are still there.
            rules.remove_folder(rules.INBOX)
            rules.write_json(rules.ROUND / "checked.json", checked)
    except RoundError as error:
        print(f"Stopped: {error}")
        return 1
    print(f"Accepted: {len(checked.items)} items in {len(checked.groups)} groups")
    print(f"Spam: {sum(item.kind == 'spam' for item in checked.items)}")
    print(f"Rejected, new again in the next round: {', '.join(checked.rejected) or 'none'}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
