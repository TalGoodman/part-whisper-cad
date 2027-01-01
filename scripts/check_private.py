"""Looks for secrets and personal data before anything becomes public.

    python scripts/check_private.py            every file that Git tracks or would add
    python scripts/check_private.py --history  also every commit that is not on GitHub yet
    python scripts/check_private.py --ci       on GitHub: also the commits of the pull request

It never prints what it found, only where. Files that were deleted in a later commit count too,
because they stay in the history. Archives are opened in memory. Tags are only checked with
--history, before they leave this computer. If something harmless is found, --fingerprints prints a code for
it, which goes into ALLOWED with a reason.
"""

from __future__ import annotations

import bz2
import functools
import hashlib
import io
import lzma
import os
import re
import struct
import subprocess
import sys
import zipfile
import zlib
from collections.abc import Callable, Iterable, Iterator
from dataclasses import dataclass
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
NOREPLY = re.compile(
    r"^(\d+\+)?[\w.-]+(\[bot\])?@users\.noreply\.github\.com$|^noreply@(github|anthropic)\.com$"
)
MADE_UP_DOMAIN = re.compile(r"(?i)@(?:[\w-]+\.)*(?:example(?:\.(?:com|org|net))?|test|invalid)$")
"""Nobody can own these names, so examples and tests use them."""
PLAIN_ADDRESS = re.compile(r"@(?:[a-z0-9-]{3,}\.)+[a-z]{2,}$")
"""In a file full of numbers, such as STL, any bytes can look like an address by chance."""
ALLOWED = {
    "bf0045fc2af289c1": "a made-up token in feedback/service/test/suite.ts, which says so itself",
    "f2f4235fecaadb62": "a made-up secret in feedback/service/test/suite.ts, which says so itself",
}
"""The first 16 characters of the SHA-256 of a harmless text, and why it is harmless"""


def looks_random(value: str) -> bool:
    """Letters and digits without a pattern, unlike names in code."""
    return (
        len(set(value)) >= 10
        and any(letter.isdigit() for letter in value)
        and any(letter.isalpha() for letter in value)
    )


def is_secret(found: re.Match[str]) -> bool:
    quoted, value = found["quote"], found["value"]
    return (bool(quoted) and len(value) >= 24) or looks_random(value)


def is_private_address(found: re.Match[str]) -> bool:
    return not (
        NOREPLY.match(found[0])
        or MADE_UP_DOMAIN.search(found[0])
        or found[0].lower() == "git@github.com"
        # A line break in code, and then a decorator
        or (
            re.match(r"[nrt]@", found[0])
            and found.string[found.start() - 1 : found.start()] == "\\"
        )
        # A picture for a sharp screen, such as icon@2x.png
        or re.search(r"@\dx\.\w+$", found[0])
    )


@dataclass(frozen=True)
class Rule:
    pattern: re.Pattern[str]
    needles: tuple[str, ...]
    """One of them, in small letters, is in every match. A text without them is not searched."""
    accept: Callable[[re.Match[str]], bool] = lambda found: True


def rule(
    pattern: str, *needles: str, accept: Callable[[re.Match[str]], bool] = lambda found: True
) -> Rule:
    return Rule(re.compile(pattern), needles, accept)


# Not "\b" in front of a token, because "_" counts as a letter there: KEY_ghp_...
START = r"(?<![A-Za-z0-9])"
NOT_A_PERSON = (
    r"(?!(?:public|default|runner|runneradmin|you|your-?name|name)(?![\w-])|[<%${*\[(]|\.\.\.)"
)
VALUE = r"(?P<value>[A-Za-z0-9+/_=.~-]{20,})"
RULES = {
    "private key": rule(r"-----BEGIN [A-Z ]{0,40}PRIVATE KEY", "-----begin"),
    "GitHub token": rule(
        START + r"(?:gh[pousr]_[A-Za-z0-9]{30,}|github_pat_[A-Za-z0-9_]{40,})",
        "ghp_", "gho_", "ghu_", "ghs_", "ghr_", "github_pat_",
    ),
    "Anthropic key": rule(START + r"sk-ant-[A-Za-z0-9_-]{20,}", "sk-ant-"),
    "API key": rule(START + r"sk-(?:proj-)?[A-Za-z0-9_-]{32,}", "sk-"),
    "payment key": rule(START + r"[rs]k_live_[A-Za-z0-9]{16,}", "k_live_"),
    "AWS key": rule(START + r"(?:AKIA|ASIA)[0-9A-Z]{16}(?![A-Za-z0-9])", "akia", "asia"),
    "Google key": rule(
        START + r"(?:AIza[0-9A-Za-z_-]{35}|GOCSPX-[0-9A-Za-z_-]{20,})", "aiza", "gocspx-"
    ),
    "Slack token": rule(START + r"xox[abeprs]-[A-Za-z0-9-]{10,}", "xox"),
    "npm token": rule(START + r"npm_[A-Za-z0-9]{30,}", "npm_"),
    "PyPI token": rule(START + r"pypi-[A-Za-z0-9_-]{40,}", "pypi-"),
    "Hugging Face token": rule(START + r"hf_[A-Za-z0-9]{30,}", "hf_"),
    # The public site key of Turnstile starts in the same way, but is shorter.
    "Turnstile secret": rule(START + r"0x4[A-Za-z0-9_-]{30,}", "0x4"),
    "web token": rule(
        START + r"eyJ[A-Za-z0-9_-]{15,}\.eyJ[A-Za-z0-9_-]{15,}\.[A-Za-z0-9_-]{10,}", "eyj"
    ),
    "secret in a header": rule(
        r"(?i)(?:bearer|basic|authorization\W{1,5}token)\s{1,5}" + VALUE,
        "bearer", "basic", "authorization",
        accept=lambda found: looks_random(found["value"]),
    ),
    "secret in an assignment": rule(
        r"(?i)(?:secret|token|passw(?:or)?d|credential|(?:api|access|private|sender)[_-]?key)"
        r"[\w-]{0,30}\\?[\"'`]?(?:\s{0,5}:\s{0,5}[\w.\[\]| ]{1,40}=|\s{0,5}[:=]>?)\s{0,5}"
        r"\\?(?P<quote>[\"'`]?)" + VALUE + r"(?![\w(\[])",
        "secret", "token", "passw", "credential", "key",
        accept=is_secret,
    ),
    # Only in quotes, and with a letter and a digit. Other short words are names far too often.
    "short password": rule(
        r"(?i)(?:passw(?:or)?d|passphrase|pwd|secret|token)[\w-]{0,30}\\?[\"'`]?\s{0,5}[:=]>?\s{0,5}"
        r"\\?[\"'`](?![$<{%])(?=[^\"'`\s\\]{0,19}[0-9])(?=[^\"'`\s\\]{0,19}[a-z])"
        r"[^\"'`\s\\]{8,19}\\?[\"'`]",
        "passw", "passphrase", "pwd", "secret", "token",
    ),
    "password in an address": rule(
        r"://[^\s/:@\"'<>`]{0,100}:(?![<$%{]|\.\.\.)[^\s/@\"'<>`]{3,200}@[\w.\[-]+", "://",
        accept=lambda found: not MADE_UP_DOMAIN.search(found[0]),
    ),
    "private Windows path": rule(
        r"(?i)(?<![a-z])[a-z](?::|%3a)(?:[\\/]{1,4}|%5c)users(?:[\\/]{1,4}|%5c)"
        + NOT_A_PERSON + r"[^\\/\s\"'`]+",
        "users",
    ),
    "private Windows path in another form": rule(
        r"(?i)(?:/[a-z]/users/|(?<![a-z])[a-z]--users-)" + NOT_A_PERSON + r"[^\\/\s\"'`]+",
        "users",
    ),
    "private home path": rule(
        r"(?<![\w.])/(?:home|Users)/" + NOT_A_PERSON + r"[A-Za-z][\w.-]*", "/home/", "/users/"
    ),
    "private email address": rule(
        START + r"(?<![\w.+-])[\w.+-]+@(?:[\w-]{1,63}\.)+[A-Za-z]{2,}(?![\w-])",
        "@",
        accept=is_private_address,
    ),
}  # fmt: skip


def git(*arguments: str) -> str:
    return git_bytes(*arguments).decode("utf-8", errors="replace")


def git_bytes(*arguments: str, given: bytes | None = None) -> bytes:
    return subprocess.run(
        ["git", *arguments], cwd=ROOT, capture_output=True, check=True, input=given
    ).stdout


@functools.cache
def private_terms() -> tuple[str, ...]:
    """Things that are private on this computer. They are read, not written down here."""
    folders = {ROOT, Path(git("rev-parse", "--path-format=absolute", "--git-common-dir").strip())}
    terms = set()
    for folder in folders:
        text = os.path.normpath(folder.parent if folder.name == ".git" else folder)
        slashes = text.replace("\\", "/")
        terms |= {text, slashes, text.replace("\\", "\\\\")}
        if text[1:2] == ":":
            terms |= {f"/{slashes[0]}{slashes[2:]}", re.sub(r"[:\\/.]", "-", text)}
    for scope in ("--global", "--system"):
        found = subprocess.run(
            ["git", "config", scope, "--get", "user.email"],
            capture_output=True,
            text=True,
            check=False,
        ).stdout.strip()
        if found and not NOREPLY.match(found):
            terms.add(found)
    return tuple(sorted(term.lower() for term in terms))


def code_of(value: str) -> str:
    return hashlib.sha256(value.encode("utf-8", "replace")).hexdigest()[:16]


def find(text: str, terms: Iterable[str] = ()) -> Iterator[tuple[str, int, str]]:
    """The kind, the place and the value of everything private in a text."""
    small = text.lower()
    for name, one in RULES.items():
        if any(needle in small for needle in one.needles):
            for match in one.pattern.finditer(text):
                if one.accept(match) and code_of(match[0]) not in ALLOWED:
                    yield name, match.start(), match[0]
    for term in terms:
        if (place := small.find(term)) >= 0:
            yield "private detail of this computer", place, term


def kinds(text: str) -> set[str]:
    """What kinds of private data are in a text, without the values. Also used by feedback/."""
    return {name for name, _, _ in find(text, private_terms())}


# Files


def picture_parts(data: bytes) -> tuple[str, bool]:
    """The readable parts of a PNG file, and whether it has any that people don't see."""
    text, extra, at = [], False, 8
    while at + 8 <= len(data):
        size, kind = struct.unpack(">I4s", data[at : at + 8])
        if kind != b"IDAT":
            text.append(data[at + 8 : at + 8 + size])
        extra |= kind in {b"tEXt", b"zTXt", b"iTXt", b"eXIf"}
        at += size + 12
        if kind == b"IEND":
            break
    return readable(b"\n".join(text)), extra or at < len(data)


def readable(data: bytes) -> str:
    """The text in a file that is not plain UTF-8, such as UTF-16 or a font. UTF-16 is found by
    leaving out the zeros between its letters."""
    runs = re.findall(rb"[\x20-\x7e]{6,}", data)
    runs += re.findall(rb"[\x20-\x7e]{6,}", data.replace(b"\0", b""))
    return b"\n".join(runs).decode("ascii")


MAX_UNPACKED = 100_000_000
"""For one archive with everything in it. More than that is refused, not skipped."""
MAX_DEPTH = 3


class ArchiveError(RuntimeError):
    """This archive can't be checked."""


class Budget:
    """How much may still be unpacked, for an archive and everything inside it"""

    def __init__(self) -> None:
        self.room = MAX_UNPACKED

    def take(self, content: bytes) -> bytes:
        self.room -= len(content)
        if self.room < 0:
            raise ArchiveError
        return content


def unpack(data: bytes, budget: Budget) -> list[tuple[str, bytes]] | None:
    """The names and contents in a zip, 3MF, gz, bz2 or xz file. None for any other file."""
    packed = {b"\x1f\x8b": "gz", b"BZh": "bz2", b"\xfd7zXZ\0": "xz"}
    kind = next((kind for start, kind in packed.items() if data.startswith(start)), None)
    if data.startswith((b"7z\xbc\xaf\x27\x1c", b"Rar!\x1a\x07", b"\x28\xb5\x2f\xfd")):
        raise ArchiveError
    try:
        if kind:
            whole, rest = b"", data
            while rest.strip(b"\0"):
                tool = {
                    "gz": lambda: zlib.decompressobj(31),
                    "bz2": bz2.BZ2Decompressor,
                    "xz": lzma.LZMADecompressor,
                }[kind]()
                whole += budget.take(tool.decompress(rest, budget.room + 1))
                if not tool.eof:
                    raise ArchiveError
                rest = tool.unused_data
            return [("", whole)]
        if b"PK\x05\x06" not in data or not zipfile.is_zipfile(io.BytesIO(data)):
            return None
        found = []
        with zipfile.ZipFile(io.BytesIO(data)) as archive:
            for entry in archive.infolist():
                with archive.open(entry) as file:
                    content = budget.take(file.read(budget.room + 1))
                found.append((entry.filename, content))
        return found
    except (OSError, EOFError, RuntimeError, ValueError, NotImplementedError, zlib.error,
            lzma.LZMAError, zipfile.BadZipFile):  # fmt: skip
        raise ArchiveError from None


def hidden(name: str, terms: Iterable[str]) -> str:
    """A file name for the output, without what may be private in it."""
    for _, _, value in find(name, terms):
        name = re.sub(re.escape(value), "(hidden)", name, flags=re.IGNORECASE)
    return name


def check_name(what: str, name: str, terms: Iterable[str], show: bool = False) -> list[str]:
    """For names of files, branches, tags and authors"""
    return [
        f"{what} {hidden(name, terms)}: {kind} in the name{f' [{code_of(value)}]' if show else ''}"
        for kind, _, value in find(name, terms)
    ]


def check_file(
    name: str,
    data: bytes,
    terms: Iterable[str],
    show: bool = False,
    where: str | None = None,
    depth: int = 0,
    budget: Budget | None = None,
) -> list[str]:
    where = where or hidden(name, terms)
    found = check_name("file in an archive" if depth else "file", name, terms, show)
    file = name.rsplit("/", 1)[-1].lower()
    if file.startswith((".env", ".dev.vars")) and not file.endswith(".example"):
        found.append(f"{where}: this file must not be published")
    try:
        budget = budget or Budget()
        inside = unpack(data, budget)
        if inside and depth >= MAX_DEPTH:
            raise ArchiveError
    except ArchiveError:
        inside = None
        found.append(
            f"{where}: an archive that can't be checked. It is damaged, locked or too large"
        )
    for inner, content in inside or []:
        place = f"{where} > {hidden(inner, terms) or 'content'}"
        found += check_file(inner, content, terms, show, place, depth + 1, budget)
    binary = True
    if data.startswith(b"\x89PNG"):
        text, extra = picture_parts(data)
        if extra:
            found.append(f"{where}: a picture with hidden text. Save it without extra data")
    elif re.search(rb"Exif\0\0|http://ns\.adobe\.com/xap/|<x:xmpmeta", data[:200_000]):
        text = readable(data)
        if name.lower().endswith((".jpg", ".jpeg", ".webp", ".gif", ".tif", ".tiff", ".heic")):
            found.append(f"{where}: a picture with hidden text. Save it without extra data")
    elif b"\0" in data:
        text = readable(data)
    else:
        text, binary = data.decode("utf-8", errors="replace"), False
    for kind, place, value in find(text, terms):
        if binary and kind == "private email address" and not PLAIN_ADDRESS.search(value):
            continue
        line = text.count("\n", 0, place) + 1
        found.append(f"{where}:{line}: {kind}{f' [{code_of(value)}]' if show else ''}")
    return found


# History


def new_commits(ci: bool) -> list[str]:
    """Arguments for "git rev-list" that name the commits to check."""
    if not ci:
        return ["HEAD", "--branches", "--tags", "--not", "--remotes"]
    if git("rev-parse", "--is-shallow-repository").strip() == "true":
        raise SystemExit("The history is not complete here, so it can't be checked.")
    # GitHub checks out a merge commit. Its first parent is the branch that the work goes into.
    parents = git("rev-list", "--parents", "-n", "1", "HEAD").split()[1:]
    return ["HEAD", *(["--not", parents[0]] if parents else [])]


def check_history(
    wanted: list[str], terms: Iterable[str], known: set[str], show: bool, ci: bool = False
) -> list[str]:
    """Messages, authors and every version of every file, also of files that are gone later."""
    found = []
    fields = git("log", "--format=%H%x00%P%x00%ae%x00%ce%x00%an%n%cn%x00%B%x00", *wanted)
    head = git("rev-parse", "HEAD").strip()
    rows = zip(*[iter(fields.split("\0")[:-1])] * 6, strict=True)
    for commit, parents, author, committer, people, message in rows:
        commit = commit.strip()
        where = f"commit {commit[:8]}"
        found += check_file("", message.encode(), terms, show, where)
        for person in people.split("\n"):
            found += check_name(f"{where}, author", person, terms, show)
        # GitHub makes this commit itself, only for the checks.
        merged_by_github = ci and commit == head and " " in parents
        if not merged_by_github and not (NOREPLY.match(author) and NOREPLY.match(committer)):
            found.append(f"{where}: author address is not a noreply address")
    names: dict[str, str] = {}
    for line in git("rev-list", "--objects", *wanted).splitlines():
        name, _, path = line.partition(" ")
        names[name] = path
    wanted_objects = [name for name in names if name not in known]
    data = git_bytes("cat-file", "--batch", given="\n".join(wanted_objects).encode() + b"\n")
    at = 0
    while at < len(data):
        end = data.index(b"\n", at)
        name, kind, size = data[at:end].decode().split()
        at = end + 1 + int(size) + 1
        if kind == "blob":
            where = f"{hidden(names[name], terms)} in an earlier commit ({name[:8]})"
            found += check_file(names[name], data[end + 1 : at - 1], terms, show, where)
    return found


def check_names_in_git(terms: Iterable[str], show: bool) -> list[str]:
    """Names of branches and tags, and the messages and authors that only a tag holds"""
    found = []
    for name in git("for-each-ref", "--format=%(refname:short)", "refs/heads").splitlines():
        found += check_name("branch", name, terms, show)
    fields = "%(objecttype)%00%(refname:short)%00%(taggername)%00%(taggeremail)%00%(contents)%00"
    rows = git("for-each-ref", f"--format={fields}", "refs/tags").split("\0")[:-1]
    for kind, name, person, address, message in zip(*[iter(rows)] * 5, strict=True):
        found += check_name("tag", name, terms, show)
        if kind.strip() != "tag":
            continue
        where = f"tag {hidden(name, terms)}"
        found += check_name(f"{where}, author", person, terms, show)
        found += check_file("", message.encode(), terms, show, where)
        if not NOREPLY.match(address.strip("<>")):
            found.append(f"{where}: author address is not a noreply address")
    return found


def main(arguments: list[str] | None = None) -> int:
    arguments = sys.argv[1:] if arguments is None else arguments
    ci, show = "--ci" in arguments, "--fingerprints" in arguments
    terms = () if ci else private_terms()
    found: list[str] = []
    known: set[str] = set()
    for name in filter(
        None, git("ls-files", "--cached", "--others", "--exclude-standard", "-z").split("\0")
    ):
        path = ROOT / name
        if path.is_file():
            data = path.read_bytes()
            found += check_file(name, data, terms, show)
            # The name that Git gives to this content, so that it is not read twice
            known.add(
                hashlib.sha1(b"blob %d\0" % len(data) + data, usedforsecurity=False).hexdigest()
            )
    if ci or "--history" in arguments:
        found += check_history(new_commits(ci), terms, known, show, ci)
    if "--history" in arguments:
        found += check_names_in_git(terms, show)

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
