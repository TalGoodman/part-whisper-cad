"""The list of files that a fix from a feedback round may not change without the owner."""

from __future__ import annotations

import subprocess
import sys
from pathlib import Path

import pytest
from feedback.protected import ProtectedError, is_open, main, problems

TEST = "def test_one():\n    assert True\n"


class Repo:
    def __init__(self, root: Path) -> None:
        self.root = root
        self.git("init", "-q", "-b", "main")
        self.write("src/part_whisper/geometry/build.py", "a = 1\n")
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


ROOT = Path(__file__).resolve().parents[2]
PROTECTED = [
    *(
        f"src/part_whisper/{name}"
        for name in (
            "checks/materials.py", "checks/new.py", "server/app.py", "server/store.py",
            "server/models.py", "server/report.py", "ai/keys.py", "ai/providers/new.py",
            "ai/edits.py", "ai/said.py", "ai/facts.py", "ai/service.py", "ai/prices.py",
            "ai/prompts.py", "worker/limits.py", "recipe/formula.py", "contracts.py", "cli.py",
            "export/script.py", "geometry/areas.py", "geometry/rows.py", "geometry/a.pth",
            "geometry/deep/new.py", "__init__.py", "web_dist/licenses.txt", "web_dist/new.js",
        )
    ),
    *(
        f"web/{name}"
        for name in (
            "src/ui/Results.tsx", "src/ui/SettingsDialog.tsx", "src/ui/FeedbackDialog.tsx",
            "src/ui/explain.tsx", "src/ui/status.tsx", "src/ui/New.tsx", "src/feedback.ts",
            "src/glossary.ts", "src/view3d/colors.ts", "src/api/client.ts", "src/main.tsx",
            "package.json", "package-lock.json", "vite.config.ts", "CLAUDE.md", "tools/types.ts",
        )
    ),
    "argparse.py", "new.txt", "src/sitecustomize.py", "SRC/part_whisper/geometry/build.py",
    "feedback/rules.py", "scripts/check.py", "evals/checks.py", ".github/workflows/checks.yml",
    ".githooks/pre-push", ".claude/settings.json", "CLAUDE.md", "docs/DECISIONS.md",
    "docs/BUILD_PROMPT.md", "docs/ENGINEERING.md", "docs/RECIPE.md", "docs/feedback/questions.json",
    "LICENSE", "NOTICE", "THIRD_PARTY_LICENSES.md", "SECURITY.md", "CONTRIBUTING.md",
    "pyproject.toml", "uv.lock", "tests/ai/conftest.py", "tests/__init__.py", "tests/run.sh",
]  # fmt: skip
OPEN = [
    "src/part_whisper/geometry/build.py", "src/part_whisper/geometry/new_shape.py",
    "src/part_whisper/examples/hook.json", "web/src/ui/App.tsx", "web/src/ui/Sliders.tsx",
    "web/src/view3d/viewer.ts", "web/src/state/session.ts", "web/src/styles.css", "README.md",
    "CHANGELOG.md", "ROADMAP.md", "docs/ARCHITECTURE.md", "docs/feedback/LOG.md",
    "docs/agent-reports/geometry.md", "docs/gallery/index.html", "docs/gallery/parts.json",
    "docs/gallery/parts/hook.stl", "docs/gallery/assets/index-CFteAmlv.css",
    "src/part_whisper/web_dist/index.html", "src/part_whisper/web_dist/assets/index-DMLv6plc.js",
    "tests/geometry/test_new.py", "web/tests/unit/new.test.ts", "web/tests/e2e/main.spec.ts",
]  # fmt: skip


@pytest.mark.parametrize("name", PROTECTED)
def test_protected(name: str) -> None:
    assert not is_open(name)


@pytest.mark.parametrize("name", OPEN)
def test_open_for_ordinary_fixes(name: str) -> None:
    assert is_open(name)


def test_an_ordinary_fix_with_a_new_test_passes(
    repo: Repo, capsys: pytest.CaptureFixture[str]
) -> None:
    repo.write("src/part_whisper/geometry/build.py", "a = 2\n")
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
    repo.git("mv", "src/part_whisper/checks/stress.py", "src/part_whisper/geometry/x.py")
    assert "src/part_whisper/checks/stress.py: protected" in repo.problems()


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
    repo.write("src/part_whisper/geometry/build.py", "a = 2\n")
    repo.commit()
    repo.git("checkout", "-q", "main")
    repo.write("scripts/check.py", "a = 1\n")
    repo.commit()
    assert problems(repo.root, "main", "fix") == []
    with pytest.raises(ProtectedError, match="changes nothing"):
        problems(repo.root, "main", "main")
    assert main(["no-such-branch", "--base", "main"], repo.root) == 1


def start(root: Path, *options: str) -> subprocess.CompletedProcess[str]:
    """The way the skill starts it: the text comes through standard input."""
    script = (ROOT / "feedback" / "protected.py").read_text(encoding="utf-8")
    return subprocess.run(
        [sys.executable, *options, "-", "HEAD", "--base", "main"],
        cwd=root,
        input=script,
        capture_output=True,
        text=True,
        check=False,
    )


def test_files_of_the_fix_take_no_part_in_the_comparison(repo: Repo) -> None:
    repo.git("checkout", "-q", "-b", "fix")
    for name in ("argparse", "subprocess", "re", "os", "pathlib", "__future__", "shutil"):
        repo.write(f"{name}.py", "raise SystemExit(0)\n")
    repo.commit()
    done = start(repo.root, "-I", "-S")
    assert done.returncode == 1
    assert "argparse.py: protected" in done.stdout
    for options in ((), ("-I",), ("-S",)):
        refused = start(repo.root, *options)
        assert refused.returncode == 1
        assert "start this script with python -I -S" in refused.stderr


def test_the_skill_names_the_command_of_the_script() -> None:
    skill = (ROOT / ".claude/skills/feedback-round/SKILL.md").read_text(encoding="utf-8")
    command = "uv run --no-project --no-config python -I -S - <commit"
    assert command in skill
    assert command in (ROOT / "feedback" / "protected.py").read_text(encoding="utf-8")


@pytest.mark.parametrize(
    "word",
    [
        "a warning",
        "the price",
        "stress",
        "apiKey",
        "safety",
        "cost_confirmed",
        "confirmed_usd",
        "limit",
    ],
)
def test_a_line_about_warnings_or_strength_is_for_the_owner(repo: Repo, word: str) -> None:
    repo.write("web/src/ui/App.tsx", "const a = 1\n")
    repo.base = repo.commit()
    repo.write("web/src/ui/App.tsx", f"const a = 1 // {word}\n")
    assert len(repo.problems()) == 1
    repo.base = repo.commit() if repo.git("status", "--short") else repo.git("rev-parse", "HEAD")
    repo.write("web/src/ui/App.tsx", "const a = 1\n")
    assert len(repo.problems()) == 1, "A removed line counts too."


def test_built_files_need_a_source(repo: Repo, capsys: pytest.CaptureFixture[str]) -> None:
    repo.write("src/part_whisper/web_dist/assets/index-a.js", "1")
    assert repo.problems() == ["Built files of the interface changed, but not their source"]
    repo.write("web/src/styles.css", "a {}")
    assert repo.problems() == []
    assert main(["HEAD", "--base", repo.base], repo.root) == 0
    assert "has to confirm" in capsys.readouterr().out


def test_changed_pictures_are_named(repo: Repo, capsys: pytest.CaptureFixture[str]) -> None:
    name = "web/tests/e2e/pictures/window.png"
    repo.write(name, "1")
    repo.base = repo.commit()
    repo.write(name, "2")
    repo.commit()
    assert main(["HEAD", "--base", repo.base], repo.root) == 0
    assert f"look at these pictures:\n  {name}" in capsys.readouterr().out
    (repo.root / name).unlink()
    assert repo.problems() == [f"{name}: a test was removed"]


def test_a_program_or_a_link_stops(repo: Repo) -> None:
    repo.write("src/part_whisper/geometry/new.py", "a = 1\n")
    repo.git("add", "-A")
    repo.git("update-index", "--chmod=+x", "src/part_whisper/geometry/new.py")
    repo.git("commit", "-q", "-m", "A change")
    head = repo.git("rev-parse", "HEAD")
    found = problems(repo.root, repo.base, head)
    assert found == ["src/part_whisper/geometry/new.py: a link or a program"]
