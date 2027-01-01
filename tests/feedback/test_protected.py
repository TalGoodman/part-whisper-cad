"""The list of files that a fix from a feedback round may not change without the owner."""

from __future__ import annotations

import subprocess
from pathlib import Path

import pytest
from feedback.protected import ProtectedError, is_protected, main, problems

TEST = "def test_one():\n    assert True\n"


class Repo:
    def __init__(self, root: Path) -> None:
        self.root = root
        self.git("init", "-q", "-b", "main")
        self.write("src/part_whisper/ai/said.py", "a = 1\n")
        self.write("src/part_whisper/checks/stress.py", "LIMIT = 2\n")
        self.write("tests/ai/test_said.py", TEST)
        self.base = self.commit()

    def git(self, *arguments: str) -> str:
        who = ("-c", "user.name=Test", "-c", "user.email=test@test.example")
        plain = ("-c", "core.hooksPath=none", "-c", "commit.gpgsign=false")
        done = subprocess.run(
            ["git", *who, *plain, *arguments],
            cwd=self.root,
            capture_output=True,
            text=True,
            check=True,
        )
        return done.stdout.strip()

    def write(self, name: str, text: str) -> None:
        path = self.root / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8", newline="\n")

    def commit(self) -> str:
        self.git("add", "-A")
        self.git("commit", "-q", "-m", "A change")
        return self.git("rev-parse", "HEAD")

    def problems(self) -> list[str]:
        return problems(self.root, self.base, self.commit())


@pytest.fixture
def repo(tmp_path: Path) -> Repo:
    return Repo(tmp_path)


@pytest.mark.parametrize(
    "name",
    [
        "src/part_whisper/checks/materials.py", "src/part_whisper/server/app.py",
        "src/part_whisper/ai/keys.py", "src/part_whisper/ai/providers/new.py",
        "src/part_whisper/worker/limits.py", "src/part_whisper/recipe/formula.py",
        "SRC/part_whisper/Checks/stress.py", "feedback/rules.py", "scripts/check.py",
        ".github/workflows/checks.yml", ".githooks/pre-push", ".claude/settings.json", "CLAUDE.md",
        "web/CLAUDE.md", "docs/DECISIONS.md", "LICENSE", "NOTICE", "THIRD_PARTY_LICENSES.md",
        "pyproject.toml", "uv.lock", "web/package.json", "web/package-lock.json",
        "web/vite.config.ts", "tests/ai/conftest.py",
    ],
)  # fmt: skip
def test_protected(name: str) -> None:
    assert is_protected(name)


@pytest.mark.parametrize(
    "name",
    [
        "src/part_whisper/ai/said.py", "src/part_whisper/geometry/holes.py", "CHANGELOG.md",
        "web/src/App.tsx", "docs/feedback/LOG.md", "ROADMAP.md", "tests/ai/test_said.py",
    ],
)  # fmt: skip
def test_not_protected(name: str) -> None:
    assert not is_protected(name)


def test_an_ordinary_fix_with_a_new_test_passes(
    repo: Repo, capsys: pytest.CaptureFixture[str]
) -> None:
    repo.write("src/part_whisper/ai/said.py", "a = 2\n")
    repo.write("tests/ai/test_said.py", TEST + "\n\ndef test_two():\n    assert 2\n")
    repo.write("tests/ai/test_new.py", "# The only test that skips nothing\n" + TEST)
    head = repo.commit()
    assert problems(repo.root, repo.base, head) == []
    assert main([head, "--base", repo.base], repo.root) == 0
    assert head in capsys.readouterr().out


def test_a_protected_file_stops_whatever_the_fix_is_called(
    repo: Repo, capsys: pytest.CaptureFixture[str]
) -> None:
    repo.write("src/part_whisper/checks/stress.py", "LIMIT = 1\n")
    head = repo.commit()
    assert main([head, "--base", repo.base], repo.root) == 1
    assert "checks/stress.py: protected" in capsys.readouterr().out


def test_moving_a_protected_file_away_stops(repo: Repo) -> None:
    repo.git("mv", "src/part_whisper/checks/stress.py", "src/part_whisper/stress.py")
    assert repo.problems() == ["src/part_whisper/checks/stress.py: protected"]


@pytest.mark.parametrize(
    "text",
    [
        "",
        "def test_one():\n    assert 1\n",
        "import pytest\n\n\n@pytest.mark.skip\n" + TEST,
        "import pytest\n\n\n@pytest.mark.xfail(reason='x')\n" + TEST,
    ],
)
def test_a_weaker_test_stops(repo: Repo, text: str) -> None:
    repo.write("tests/ai/test_said.py", text)
    assert len(repo.problems()) == 1


def test_a_removed_test_stops(repo: Repo) -> None:
    (repo.root / "tests/ai/test_said.py").unlink()
    assert repo.problems() == ["tests/ai/test_said.py: a test was removed"]


def test_work_that_came_into_main_meanwhile_does_not_count(repo: Repo) -> None:
    repo.git("checkout", "-q", "-b", "fix")
    repo.write("src/part_whisper/ai/said.py", "a = 2\n")
    repo.commit()
    repo.git("checkout", "-q", "main")
    repo.write("scripts/check.py", "a = 1\n")
    repo.commit()
    assert problems(repo.root, "main", "fix") == []
    with pytest.raises(ProtectedError, match="changes nothing"):
        problems(repo.root, "main", "main")
    assert main(["no-such-branch", "--base", "main"], repo.root) == 1
