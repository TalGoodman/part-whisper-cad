"""Sets up the anonymous service, once the owner has signed in to Cloudflare. Secrets are handled
here, so that nobody sees them: they are made in memory, go to Cloudflare, and are never printed.

    uv run python -m feedback.service_setup first-deploy
        makes the read token and the key for sender codes, and deploys the closed form
    uv run python -m feedback.service_setup widget --hostname <address of the form>
        creates the Turnstile check, stores its secret, and writes service.json
    uv run python -m feedback.service_setup new-token
        replaces the read token, for example after somebody may have seen it
    uv run python -m feedback.service_setup test
        checks the live form from outside, without storing a message

Each command has a --dry-run that only prints what it would do.
"""

from __future__ import annotations

import argparse
import json
import re
import secrets
import shutil
import subprocess
import sys
import tempfile
from collections.abc import Sequence
from pathlib import Path

import httpx
import keyring
from keyring.errors import KeyringError

from feedback.service_client import SETTINGS, STORE, TOKEN_NAME, ServiceError, connect, stored_token

NAME = "part-whisper-feedback"
ADDRESS = re.compile(rf"{NAME}\.[a-z0-9-]+\.workers\.dev")


class SetupError(RuntimeError):
    """A step did not work. The message never holds a secret."""


class Cloudflare:
    """Runs the `cf` of feedback/service. Its output is only shown after secrets are taken out."""

    def __init__(
        self, command: Sequence[str] | None = None, folder: Path = SETTINGS.parent
    ) -> None:
        self.command = list(command or [shutil.which("npx") or "npx", "--no-install", "cf"])
        self.folder = folder

    def run(self, *arguments: str, given: str | None = None, hide: Sequence[str] = ()) -> str:
        try:
            done = subprocess.run(  # noqa: S603
                [*self.command, *arguments],
                cwd=self.folder,
                input=given,
                capture_output=True,
                encoding="utf-8",
                errors="replace",
                timeout=600,
                check=False,
            )
        except (OSError, subprocess.TimeoutExpired):
            raise SetupError(f"cf could not be started or took too long: {arguments[0]}") from None
        if done.returncode:
            # The output of a command that handles secrets is not shown at all.
            detail = "" if hide or given else f"\n{done.stderr[-2000:]}"
            raise SetupError(f"cf {' '.join(arguments[:3])} failed{detail}")
        text = done.stdout + done.stderr
        for secret in hide:
            text = text.replace(secret, "(hidden)")
        return text if hide else done.stdout


def save_token(token: str) -> None:
    try:
        keyring.set_password(STORE, TOKEN_NAME, token)
    except (KeyringError, OSError, ValueError):
        raise SetupError("The credential store of this computer can't be used.") from None


def first_deploy(cloudflare: Cloudflare) -> str:
    """The form stays closed, because service.json has no site key yet."""
    settings = json.loads(SETTINGS.read_text(encoding="utf-8"))
    if not settings["database_id"]:
        raise SetupError("Write the id of the database into feedback/service/service.json first.")
    if settings["sitekey"]:
        raise SetupError("The form is set up already. Use `npx cf deploy` in feedback/service.")
    token = stored_token() or secrets.token_urlsafe(48)
    save_token(token)
    values = {
        "READ_TOKEN": token,
        "SENDER_KEY": secrets.token_urlsafe(48),
        "TURNSTILE_SECRET": "not set yet",
    }
    # cf takes the secrets of a first deploy only from a file. It is readable only for this user
    # and is gone after the command.
    with tempfile.TemporaryDirectory() as folder:
        path = Path(folder) / "values.json"
        path.write_text(json.dumps(values), encoding="utf-8")
        hide = [values["READ_TOKEN"], values["SENDER_KEY"]]
        return cloudflare.run("deploy", "--no-provision", "--secrets-file", str(path), hide=hide)


def set_secret(cloudflare: Cloudflare, name: str, value: str) -> None:
    arguments = ("workers", "secrets", "update", name, "--worker", NAME, "--type", "secret_text")
    cloudflare.run(*arguments, given=value, hide=[value])


def create_widget(cloudflare: Cloudflare, hostname: str) -> str:
    if not ADDRESS.fullmatch(hostname):
        raise SetupError(f"The address must look like {NAME}.<account>.workers.dev")
    settings = json.loads(SETTINGS.read_text(encoding="utf-8"))
    if settings["sitekey"]:
        # An earlier run stopped after this point, so only the secret is set again.
        output = cloudflare.run("turnstile", "widgets", "get", settings["sitekey"])
    else:
        output = cloudflare.run(
            "turnstile", "widgets", "create", "--name", NAME, "--domains", hostname,
            "--widget-mode", "managed",
        )  # fmt: skip
    try:
        widget = json.loads(output)
        sitekey, secret = widget["sitekey"], widget["secret"]
    except (ValueError, KeyError, TypeError):
        raise SetupError("The answer about the Turnstile check could not be read.") from None
    # The public values first, so that a second run finds the check if the next step fails.
    settings |= {"hostname": hostname, "sitekey": sitekey}
    SETTINGS.write_text(json.dumps(settings, indent=2) + "\n", encoding="utf-8", newline="\n")
    set_secret(cloudflare, "TURNSTILE_SECRET", secret)
    return sitekey


def new_token(cloudflare: Cloudflare) -> None:
    token = secrets.token_urlsafe(48)
    set_secret(cloudflare, "READ_TOKEN", token)
    save_token(token)


def check_live(transport: httpx.BaseTransport | None = None) -> list[str]:
    """What is wrong with the live form. An empty list is good."""
    service = connect()
    if service is None:
        raise SetupError("service.json has no address yet.")
    host = json.loads(SETTINGS.read_text(encoding="utf-8"))["hostname"]
    wrong = []
    with httpx.Client(base_url=f"https://{host}", timeout=30, transport=transport) as client:
        try:
            page = client.get("/")
            settings = client.get("/api/settings")
            unknown = client.get("/api/messages")
            robot = client.post(
                "/api/messages",
                headers={"Origin": f"https://{host}"},
                json={"type": "other", "message": "Test", "version": "", "token": "not-a-token"},
            )
            opened = settings.json().get("open") is True
        except (httpx.HTTPError, ValueError, AttributeError):
            raise SetupError("The form can't be reached.") from None
    if page.status_code != 200 or "default-src 'none'" not in page.headers.get(
        "Content-Security-Policy", ""
    ):
        wrong.append("the page or its security headers are missing")
    if not opened:
        wrong.append("the form is not open")
    if unknown.status_code != 401:
        wrong.append("messages can be read without the token")
    if robot.status_code != 403:
        wrong.append(
            f"a message without the check against bots got status {robot.status_code}, not 403"
        )
    try:
        service.messages()
    except ServiceError as error:
        wrong.append(str(error))
    return wrong


PLANS = {
    "first-deploy": "Would make two secrets, save the read token in the credential store, and run: "
    "cf deploy --no-provision --secrets-file <temporary file>",
    "widget": f"Would run: cf turnstile widgets create --name {NAME} --domains <hostname> "
    "--widget-mode managed, then cf workers secrets update TURNSTILE_SECRET, and write "
    "service.json",
    "new-token": "Would run: cf workers secrets update READ_TOKEN, and save the new token in the "
    "credential store",
    "test": "Would ask the live form five questions. This stores no message.",
}


def main(arguments: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Set up the anonymous feedback service.")
    parser.add_argument("command", choices=sorted(PLANS))
    parser.add_argument("--hostname", help="the address that the first deploy printed")
    parser.add_argument("--dry-run", action="store_true", help="only print what it would do")
    options = parser.parse_args(arguments)
    if options.dry_run:
        print(PLANS[options.command])
        return 0
    try:
        if options.command == "first-deploy":
            output = first_deploy(Cloudflare())
            found = ADDRESS.search(output)
            print(f"Address of the form: {found[0]}" if found else output[-3000:])
        elif options.command == "widget":
            print(f"Site key: {create_widget(Cloudflare(), options.hostname or '')}")
            print("Now run `npx cf deploy --no-provision` in feedback/service.")
        elif options.command == "new-token":
            new_token(Cloudflare())
            print("The read token was replaced.")
        else:
            wrong = check_live()
            print("\n".join(f"Wrong: {text}" for text in wrong) or "The form works as expected.")
            return 1 if wrong else 0
    except (SetupError, ServiceError) as error:
        print(f"Stopped: {error}")
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
