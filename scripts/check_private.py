"""Looks for secrets and personal data before anything becomes public.

    python scripts/check_private.py            every file that Git tracks or would add
    python scripts/check_private.py --history  also every commit that is not on GitHub yet

It never prints what it found, only where.
"""

from __future__ import annotations

import os
import re
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
NOREPLY = re.compile(
    r"^(\d+\+)?[\w.-]+(\[bot\])?@users\.noreply\.github\.com$|^noreply@(github|anthropic)\.com$"
)
PATTERNS = {
    "private key": r"-----BEGIN [A-Z ]*PRIVATE KEY",
    "GitHub token": r"\bgh[pousr]_[A-Za-z0-9]{30,}|\bgithub_pat_[A-Za-z0-9_]{40,}",
    "Anthropic key": r"\bsk-ant-[A-Za-z0-9_-]{20,}",
    "API key": r"\bsk-(?:proj-)?[A-Za-z0-9_-]{32,}",
    "AWS key": r"\b(?:AKIA|ASIA)[0-9A-Z]{16}\b",
    "Google key": r"\bAIza[0-9A-Za-z_-]{35}\b",
    "Slack token": r"\bxox[abprs]-[A-Za-z0-9-]{10,}",
    "web token": r"\beyJ[A-Za-z0-9_-]{15,}\.eyJ[A-Za-z0-9_-]{15,}\.[A-Za-z0-9_-]{10,}",
    "secret in an assignment": r"(?i)\b(?:secret|token|password|api_?key)\b[\"']?\s*[:=]\s*[\"'][A-Za-z0-9+/_=-]{24,}[\"']",
    "private Windows path": r"(?i)\b[a-z]:[\\/]{1,2}users[\\/]{1,2}(?!public\b|<|\.\.\.|you\b|name\b)[^\\/\s\"']+",
    "private home path": r"(?<![\w.])/(?:home|Users)/(?!runner\b|<|\.\.\.|you\b|name\b)[a-z][\w.-]*/",
    "private email address": r"(?i)\b[\w.+-]+@(?:gmail|googlemail|mozmail|outlook|hotmail|yahoo|icloud|proton|protonmail|gmx|web)\.[a-z.]{2,}",
}


def git(*arguments: str) -> str:
    result = subprocess.run(
        ["git", *arguments],
        cwd=ROOT,
        capture_output=True,
        check=True,
        encoding="utf-8",
        errors="replace",
    )
    return result.stdout


def private_terms() -> list[str]:
    """Things that are private on this computer. They are read, not written down here."""
    terms = [os.path.normpath(ROOT)]
    for scope in ("--global", "--system"):
        found = subprocess.run(
            ["git", "config", scope, "--get", "user.email"],
            capture_output=True,
            text=True,
            check=False,
        ).stdout.strip()
        if found and not NOREPLY.match(found):
            terms.append(found)
    return [
        form
        for term in terms
        for form in {term, term.replace("\\", "/"), term.replace("\\", "\\\\")}
    ]


def search(text: str, where: str, rules: dict[str, re.Pattern[str]]) -> list[str]:
    return [
        f"{where}:{text.count(chr(10), 0, match.start()) + 1}: {name}"
        for name, rule in rules.items()
        for match in rule.finditer(text)
    ]


def main() -> int:
    rules = {name: re.compile(pattern) for name, pattern in PATTERNS.items()}
    if "--ci" not in sys.argv:
        for number, term in enumerate(private_terms()):
            rules[f"private detail of this computer ({number + 1})"] = re.compile(
                re.escape(term), re.IGNORECASE
            )

    found: list[str] = []
    files = git("ls-files", "--cached", "--others", "--exclude-standard", "-z").split("\0")
    for name in filter(None, files):
        path = ROOT / name
        if path.name.startswith(".env") and path.name != ".env.example":
            found.append(f"{name}: this file must not be published")
        elif path.is_file():
            found += search(path.read_bytes().decode("utf-8", errors="replace"), name, rules)

    if "--history" in sys.argv:
        for commit in git("rev-list", "HEAD", "--branches", "--not", "--remotes").split():
            found += search(git("show", "--format=%B", commit), f"commit {commit[:8]}", rules)
            for address in git("show", "-s", "--format=%ae%n%ce", commit).split():
                if not NOREPLY.match(address):
                    found.append(f"commit {commit[:8]}: author address is not a noreply address")

    for line in sorted(set(found)):
        print(line)
    print(
        "Private data found. Nothing may be pushed."
        if found
        else "No secrets or private data found."
    )
    return 1 if found else 0


if __name__ == "__main__":
    sys.exit(main())
