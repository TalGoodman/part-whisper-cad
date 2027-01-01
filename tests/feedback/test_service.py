"""The Worker, its setup and its client. Nothing here talks to Cloudflare."""

from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
import sys
from pathlib import Path

import httpx
import keyring
import pytest
from feedback.service_client import Service, ServiceError
from feedback.service_setup import Cloudflare, SetupError
from keyring.errors import KeyringError

from feedback import rules, service_client, service_setup
from tests.feedback.fakes import TOKEN, FakeService

SERVICE = rules.ROOT / "feedback" / "service"
FORMS = rules.ROOT / ".github" / "ISSUE_TEMPLATE"
HOST = "part-whisper-feedback.made-up.workers.dev"


def test_the_rules_of_the_worker() -> None:
    """Runs the Worker's own tests inside Node. They need no packages and no account."""
    node = shutil.which("node")
    assert node, "These tests need Node 24 or newer"
    done = subprocess.run(
        [node, "--test", "test/rules.test.ts"],
        cwd=SERVICE,
        capture_output=True,
        encoding="utf-8",
        errors="replace",
        timeout=120,
        check=False,
        env={**os.environ, "NO_COLOR": "1"},
    )
    assert done.returncode == 0, done.stdout[-6000:] + done.stderr[-2000:]
    assert re.search(r"pass (\d+)", done.stdout)


def test_the_issue_forms_fit_the_app() -> None:
    fields = (rules.ROOT / "web" / "src" / "feedback.ts").read_text(encoding="utf-8")
    kinds = re.findall(r"'(\w+)'", fields.split("FeedbackKind =")[1].split("\n")[0])
    assert {path.stem for path in FORMS.glob("*.yml")} == {*kinds, "config"}
    for kind in kinds:
        text = (FORMS / f"{kind}.yml").read_text(encoding="utf-8")
        assert re.findall(r"^    id: (\w+)$", text, re.M) == ["message", "version", "recipe"]
        assert "**This form is public.**" in text
        assert "personal details" in text
        # feedback/collect.py looks for these headings.
        for label in ("Your message", "App version", "Part recipe"):
            assert f"label: {label}\n" in text
    config = (FORMS / "config.yml").read_text(encoding="utf-8")
    assert "blank_issues_enabled: false" in config
    assert "/security/advisories/new" in config


@pytest.fixture
def store(monkeypatch: pytest.MonkeyPatch) -> dict[str, str]:
    """A credential store in memory. The real one is never touched."""
    kept: dict[str, str] = {}
    monkeypatch.setattr(keyring, "get_password", lambda service, name: kept.get(name))
    monkeypatch.setattr(
        keyring, "set_password", lambda service, name, value: kept.update({name: value})
    )
    return kept


@pytest.fixture
def settings(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> Path:
    path = tmp_path / "service.json"
    path.write_text('{"hostname": "", "sitekey": "", "database_id": "an-id"}', encoding="utf-8")
    monkeypatch.setattr(service_client, "SETTINGS", path)
    monkeypatch.setattr(service_setup, "SETTINGS", path)
    return path


def test_no_service_until_it_is_live(store: dict[str, str], settings: Path) -> None:
    assert service_client.connect() is None
    settings.write_text(json.dumps({"hostname": HOST}), encoding="utf-8")
    with pytest.raises(ServiceError, match="not in the credential store"):
        service_client.connect()
    store["read-token"] = TOKEN
    assert isinstance(service_client.connect(), Service)


@pytest.mark.parametrize(
    "answer",
    [
        httpx.Response(401, text=f"wrong token {TOKEN}"),
        httpx.Response(302, headers={"Location": "https://evil.example"}),
        httpx.Response(200, text="no json"),
        httpx.Response(200, json=[]),
        httpx.Response(200, json={"messages": [{"id": "../../settings"}]}),
        httpx.Response(200, json={"messages": ["text"]}),
    ],
)
def test_wrong_answers_of_the_service(answer: httpx.Response) -> None:
    asked: list[str] = []

    def reply(request: httpx.Request) -> httpx.Response:
        asked.append(str(request.url))
        return answer

    with pytest.raises(ServiceError) as error:
        Service("form.example", TOKEN, httpx.MockTransport(reply)).messages()
    assert TOKEN not in str(error.value)
    assert asked == ["https://form.example/api/messages"]


def test_an_unreachable_service_hides_its_cause() -> None:
    def fail(request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError(f"with {request.headers['Authorization']}")

    with pytest.raises(ServiceError) as error:
        Service("form.example", TOKEN, httpx.MockTransport(fail)).messages()
    assert str(error.value) == "The feedback service can't be reached."
    assert error.value.__suppress_context__


FAKE_CF = """
import json, pathlib, sys
log = pathlib.Path(__file__).with_name("log.jsonl")
arguments = sys.argv[1:]
given = None if sys.stdin is None or "update" not in arguments else sys.stdin.read()
file = None
if "--secrets-file" in arguments:
    file = json.loads(pathlib.Path(arguments[-1]).read_text())
with log.open("a") as out:
    out.write(json.dumps({"arguments": arguments, "given": given, "file": file}) + "\\n")
if pathlib.Path(__file__).with_name("fail").exists():
    print(given, file, file=sys.stderr)
    sys.exit(1)
if arguments[0] == "deploy":
    print("Uploaded with", file)
    print("https://part-whisper-feedback.made-up.workers.dev")
if arguments[:2] == ["turnstile", "widgets"]:
    print(json.dumps({"sitekey": "a-site-key", "secret": "the-turnstile-secret"}))
"""


@pytest.fixture
def cf(tmp_path: Path) -> Cloudflare:
    (tmp_path / "cf.py").write_text(FAKE_CF, encoding="utf-8")
    return Cloudflare([sys.executable, str(tmp_path / "cf.py")], tmp_path)


def calls(folder: Path) -> list[dict[str, object]]:
    return [json.loads(line) for line in (folder / "log.jsonl").read_text().splitlines()]


def setup(monkeypatch: pytest.MonkeyPatch, cf: Cloudflare, *arguments: str) -> int:
    monkeypatch.setattr(service_setup, "Cloudflare", lambda: cf)
    return service_setup.main(list(arguments))


def test_the_setup_shows_no_secret(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
    cf: Cloudflare,
    store: dict[str, str],
    settings: Path,
    capsys: pytest.CaptureFixture[str],
) -> None:
    assert setup(monkeypatch, cf, "first-deploy") == 0
    first = store["read-token"]
    assert setup(monkeypatch, cf, "widget", "--hostname", HOST) == 0
    assert setup(monkeypatch, cf, "widget", "--hostname", HOST) == 0
    assert setup(monkeypatch, cf, "new-token") == 0
    second = store["read-token"]
    assert len(first) >= 60
    assert first != second

    deploy, create, save, get, _, replace = calls(tmp_path)
    file = deploy["file"]
    assert isinstance(file, dict)
    assert file["READ_TOKEN"] == first
    assert len({*file.values()}) == 3
    assert create["arguments"][:3] == ["turnstile", "widgets", "create"]  # type: ignore[index]
    assert get["arguments"] == ["turnstile", "widgets", "get", "a-site-key"]
    assert save["given"] == "the-turnstile-secret"
    assert replace["given"] == second
    everything = [first, second, file["SENDER_KEY"], "the-turnstile-secret"]
    for call in calls(tmp_path):
        assert not any(secret in str(call["arguments"]) for secret in everything)
    printed = capsys.readouterr()
    assert HOST in printed.out
    assert not any(secret in printed.out + printed.err for secret in everything)
    assert json.loads(settings.read_text(encoding="utf-8")) == {
        "hostname": HOST,
        "sitekey": "a-site-key",
        "database_id": "an-id",
    }


@pytest.mark.parametrize(
    "command", [["first-deploy"], ["widget", "--hostname", HOST], ["new-token"]]
)
def test_failed_steps_show_no_secret_either(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
    cf: Cloudflare,
    store: dict[str, str],
    settings: Path,
    capsys: pytest.CaptureFixture[str],
    command: list[str],
) -> None:
    store["read-token"] = TOKEN
    (tmp_path / "fail").touch()
    assert setup(monkeypatch, cf, *command) == 1
    printed = capsys.readouterr()
    assert "Stopped: cf" in printed.out
    assert store["read-token"] == TOKEN
    secrets = [TOKEN, *[str(call["given"]) for call in calls(tmp_path) if call["given"]]]
    assert not any(secret in printed.out + printed.err for secret in secrets)


def test_a_broken_credential_store_hides_its_cause(monkeypatch: pytest.MonkeyPatch) -> None:
    def fail(*_: str) -> None:
        raise KeyringError(f"could not store {TOKEN}")

    monkeypatch.setattr(keyring, "set_password", fail)
    with pytest.raises(SetupError) as error:
        service_setup.save_token(TOKEN)
    assert TOKEN not in str(error.value)


def test_the_setup_refuses_wrong_steps(
    monkeypatch: pytest.MonkeyPatch, cf: Cloudflare, store: dict[str, str], settings: Path
) -> None:
    assert setup(monkeypatch, cf, "widget", "--hostname", "evil.example") == 1
    assert setup(monkeypatch, cf, "widget") == 1
    settings.write_text('{"hostname": "", "sitekey": "", "database_id": ""}', encoding="utf-8")
    assert setup(monkeypatch, cf, "first-deploy") == 1
    for command in ("first-deploy", "widget", "new-token", "test"):
        assert setup(monkeypatch, cf, command, "--dry-run") == 0
    assert store == {}


def test_the_check_of_the_live_form(
    monkeypatch: pytest.MonkeyPatch, store: dict[str, str], settings: Path
) -> None:
    settings.write_text(json.dumps({"hostname": HOST}), encoding="utf-8")
    monkeypatch.setattr(service_setup, "connect", FakeService)
    good = {
        "/": httpx.Response(200, headers={"Content-Security-Policy": "default-src 'none'"}),
        "/api/settings": httpx.Response(200, json={"open": True}),
        "GET": httpx.Response(401),
        "POST": httpx.Response(403),
    }

    def live(**wrong: httpx.Response) -> list[str]:
        answers = good | wrong
        transport = httpx.MockTransport(
            lambda request: answers.get(request.url.path) or answers[request.method]
        )
        return service_setup.check_live(transport)

    assert live() == []
    assert live(GET=httpx.Response(200)) == ["messages can be read without the token"]
    assert len(live(POST=httpx.Response(201))) == 1
    assert len(live(**{"/": httpx.Response(200)})) == 1


def test_secrets_and_settings_in_the_repo() -> None:
    config = (SERVICE / "cloudflare.config.ts").read_text(encoding="utf-8")
    for name in ("TURNSTILE_SECRET", "READ_TOKEN", "SENDER_KEY"):
        assert f"{name}: bindings.secret()" in config
    assert set(json.loads((SERVICE / "service.json").read_text(encoding="utf-8"))) == {
        "hostname",
        "sitekey",
        "database_id",
    }
