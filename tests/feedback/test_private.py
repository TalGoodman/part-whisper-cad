"""scripts/check_private.py: what it finds, what it leaves alone, and that it reads the history."""

from __future__ import annotations

import bz2
import gzip
import io
import lzma
import struct
import subprocess
import sys
import zipfile
import zlib
from pathlib import Path

import pytest
from scripts import check_private
from scripts.check_private import check_file, kinds

# Everything is put together here, so that this file itself passes the check.
LONG = "Ab1Cd2Ef3Gh4Ij5Kl6Mn7Op8Qr9St0Uv1Wx2"
HOME = "/ho" + "me/"
USERS = "Us" + "ers"


@pytest.mark.parametrize(
    "text",
    [
        *(
            form.format(name=name, value=LONG)
            for name in ("READ_TO" + "KEN", "ANTHROPIC_API_" + "KEY", "CLOUDFLARE_API_TO" + "KEN")
            for form in (
                '{name} = "{value}"', "{name}={value}", '"{name}": "{value}"', "{name}: {value}",
                'const {name}: string = "{value}"', '{{\\"{name}\\": \\"{value}\\"}}',
            )
        ),
        "0x4" + "AAAAAAA" + LONG,
        "Authorization: Bea" + f"rer {LONG}",
        "np" + f"m_{LONG}",
        "h" + f"f_{LONG}",
        "KEY_gh" + f"p_{LONG}",
        "https://some" + "body:pass-word" + "@host.com/x",
        "/c/" + USERS + "/Somebody/x",
        "/mnt/c/" + USERS + "/Somebody/x",
        "/" + USERS + "/Somebody/x",
        "C:" + "\\" + USERS + "\\Somebody",
        "See " + HOME + "somebody",
        "somebody@" + "a-real-company.com",
        "somebody@" + "mail.university.edu",
        "pass" + 'word = "Summer2026!"',
        "DB_PASS" + "WORD: 'a1b2c3d4'",
    ],
)  # fmt: skip
def test_found(text: str) -> None:
    assert kinds(text)
    for data in (text.encode("utf-16"), text.encode("utf-16-be"), text.encode("utf-8-sig")):
        found = check_file("notes.txt", data, ())
        assert found
        assert LONG not in "".join(found)


@pytest.mark.parametrize(
    "text",
    [
        "token = secrets.token_urlsafe(48)",
        "api_key: str | None = None",
        "max_tokens: 1000",
        'password = "made-up"',
        'token: "${TOKEN_1}"',
        'password = ""  # 12345678',
        "someone@example.com, a.b@c.example, noreply@github.com, 1+name@users.noreply.github.com",
        "git@github.com:owner/repo.git",
        "icon@2x.png and @types/node and actions/checkout@v7.0.1",
        HOME + "runner/work and /" + USERS + "/<you>/x and C:\\" + USERS + "\\...",
        "https://host.com/a:b and https://user:pass@ai.example.com/v1",
        "0x4AAAAAAADnPIDROrmt1Wwj",
        r"\n@pytest.mark.skip",
    ],
)
def test_left_alone(text: str) -> None:
    assert not kinds(text)


def picture(*parts: tuple[bytes, bytes]) -> bytes:
    head = struct.pack(">2I5B", 1, 1, 8, 0, 0, 0, 0)
    chunks = [(b"IHDR", head), *parts, (b"IDAT", zlib.compress(b"\0\0")), (b"IEND", b"")]
    return b"\x89PNG\r\n\x1a\n" + b"".join(
        struct.pack(">I", len(data)) + kind + data + struct.pack(">I", zlib.crc32(kind + data))
        for kind, data in chunks
    )


def test_pictures_with_hidden_text_are_refused() -> None:
    assert check_file("a.png", picture(), ()) == []
    for kind in (b"tEXt", b"zTXt", b"iTXt", b"eXIf"):
        assert "hidden text" in check_file("a.png", picture((kind, b"Author\0x")), ())[0]
    assert "hidden text" in check_file("a.png", picture() + b"more", ())[0]
    assert "hidden text" in check_file("a.jpg", b"\xff\xd8\xff\xe1\0\x10Exif\0\0MM", ())[0]


def git(root: Path, *arguments: str) -> None:
    who = ("-c", "user.name=Test", "-c", "user.email=noreply@github.com")
    plain = ("-c", "core.hooksPath=none", "-c", "commit.gpgsign=false", "-c", "core.autocrlf=false")
    subprocess.run(["git", *who, *plain, *arguments], cwd=root, capture_output=True, check=True)


@pytest.mark.parametrize("option", ["--ci", "--history"])
def test_files_that_were_deleted_later_are_found(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, capsys: pytest.CaptureFixture[str], option: str
) -> None:
    """The same kind of merge commit that GitHub makes for a pull request."""
    monkeypatch.setattr(check_private, "ROOT", tmp_path)
    monkeypatch.setattr(check_private, "private_terms", lambda: ())
    git(tmp_path, "init", "-q", "-b", "main")
    (tmp_path / "a.txt").write_text("a")
    git(tmp_path, "add", "-A")
    git(tmp_path, "commit", "-q", "-m", "First")
    git(tmp_path, "checkout", "-q", "-b", "work")
    bad = {
        "picture.png": picture((b"tEXt", b"Author\0Somebody")),
        "wide.txt": ("np" + f"m_{LONG}").encode("utf-16"),
        "plain.txt": ("np" + f"m_{LONG}").encode(),
        ".env": b"A=1",
    }
    for name, data in bad.items():
        (tmp_path / name).write_bytes(data)
    git(tmp_path, "add", "-A", "-f")
    git(tmp_path, "commit", "-q", "-m", "Add")
    for name in bad:
        (tmp_path / name).unlink()
    git(tmp_path, "add", "-A")
    git(tmp_path, "commit", "-q", "-m", "Remove")
    assert check_private.main([]) == 0
    git(tmp_path, "checkout", "-q", "main")
    git(tmp_path, "merge", "-q", "--no-ff", "-m", "Merge", "work")
    capsys.readouterr()
    assert check_private.main([option]) == 1
    printed = capsys.readouterr().out
    for name in bad:
        assert f"{name} in an earlier commit" in printed
    assert LONG not in printed


def zipped(**files: bytes) -> bytes:
    data = io.BytesIO()
    with zipfile.ZipFile(data, "w", zipfile.ZIP_DEFLATED) as archive:
        for name, content in files.items():
            archive.writestr(name, content)
    return data.getvalue()


SECRET = ("np" + f"m_{LONG}").encode()


@pytest.mark.parametrize(
    "data",
    [
        zipped(a=SECRET),
        zipped(a=zipped(b=gzip.compress(SECRET))),
        b"a start" + zipped(a=SECRET),
        gzip.compress(b"1\n") + gzip.compress(SECRET),
        bz2.compress(SECRET),
        lzma.compress(SECRET),
        zipped(**{".dev.vars": b"A=1"}),
    ],
    ids=["zip", "nested", "later", "gz", "bz2", "xz", "settings"],
)
def test_archives_are_opened(data: bytes) -> None:
    found = check_file("part.3mf", data, ())
    assert found[0].startswith("part.3mf > ")
    assert LONG not in "".join(found)


def test_archives_that_cannot_be_checked_are_refused(monkeypatch: pytest.MonkeyPatch) -> None:
    assert check_file("a.zip", zipped(a=b"1", b=b"2"), ()) == []
    deep = zipped(a=zipped(a=zipped(a=zipped(a=b"1"))))
    locked = bytearray(zipped(a=b"1"))
    locked[locked.index(b"PK\x01\x02") + 8] |= 1
    for data in (
        deep,
        bytes(locked),
        gzip.compress(b"1")[:-6],
        b"7z\xbc\xaf\x27\x1c",
        b"Rar!\x1a\x07",
    ):
        assert "can't be checked" in check_file("a.zip", data, ())[0]
    monkeypatch.setattr(check_private, "MAX_UNPACKED", 1000)
    for data in (gzip.compress(b"1" * 1001), zipped(a=b"1" * 600, b=b"1" * 600)):
        assert "can't be checked" in check_file("a.zip", data, ())[0]
    nested = zipped(a=gzip.compress(b"1" * 600), b=gzip.compress(b"1" * 600))
    assert "can't be checked" in "".join(check_file("a.zip", nested, ()))


@pytest.mark.parametrize("name", [".env", ".env.local", "a/.dev.vars", ".Dev.Vars.production"])
def test_files_with_settings_are_refused(name: str) -> None:
    assert "must not be published" in check_file(name, b"", ())[0]
    assert check_file(".env.example", b"", ()) == []


def test_names_are_checked_and_not_shown() -> None:
    found = check_file(f"notes/{SECRET.decode()}.txt", b"", ())
    assert len(found) == 1
    assert "(hidden)" in found[0]
    assert LONG not in found[0]


def test_what_only_a_tag_or_a_name_holds_is_found(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.setattr(check_private, "ROOT", tmp_path)
    monkeypatch.setattr(check_private, "private_terms", lambda: ())
    git(tmp_path, "init", "-q", "-b", "main")
    (tmp_path / "a.txt").write_text("a")
    git(tmp_path, "add", "-A")
    git(tmp_path, "commit", "-q", "-m", "First")
    git(tmp_path, "tag", "-a", "v1", "-m", "Fine")
    assert check_private.main(["--history"]) == 0

    secret, address = SECRET.decode(), "somebody@" + "a-real-company.com"

    def lines() -> str:
        capsys.readouterr()
        assert check_private.main(["--history"]) == 1
        printed = capsys.readouterr().out
        assert LONG not in printed
        assert address not in printed
        return printed

    git(tmp_path, "tag", "-a", "v2", "-m", f"With {secret}")
    assert "tag v2:1: npm token" in lines()
    git(tmp_path, "tag", "-d", "v2")
    git(tmp_path, "-c", f"user.email={address}", "tag", "-a", "v3", "-m", "x")
    assert "tag v3: author address" in lines()
    git(tmp_path, "tag", "-d", "v3")
    git(tmp_path, "tag", secret)
    assert "tag (hidden): npm token" in lines()
    git(tmp_path, "tag", "-d", secret)
    git(tmp_path, "branch", secret)
    assert "branch (hidden): npm token" in lines()
    git(tmp_path, "branch", "-D", secret)

    # A commit that no branch holds any more
    git(tmp_path, "checkout", "-q", "--detach")
    git(tmp_path, "-c", f"user.name={address}", "commit", "-q", "--allow-empty", "-m", secret)
    git(tmp_path, "tag", "v4")
    git(tmp_path, "checkout", "-q", "main")
    printed = lines()
    assert "npm token" in printed
    assert "author (hidden): private email address" in printed


def test_help_of_the_checks_runs_nothing() -> None:
    for option in ("--help", "-h"):
        done = subprocess.run(
            [sys.executable, str(Path(check_private.__file__).with_name("check.py")), option],
            capture_output=True,
            text=True,
            check=True,
            timeout=30,
        )
        assert "--only tests" in done.stdout
        assert "passed" not in done.stdout
