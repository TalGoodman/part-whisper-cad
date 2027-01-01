"""A made-up GitHub and a made-up feedback service. They keep their state in memory."""

from __future__ import annotations

import re
from typing import Any
from uuid import UUID

import httpx
from feedback.github import GitHub, GitHubError
from feedback.rules import OWNER
from feedback.service_client import Service

TOKEN = "made-up-read-token"  # noqa: S105


class FakeGitHub(GitHub):
    """Answers the same paths as the API of GitHub."""

    def __init__(self) -> None:
        super().__init__(["a-tool-that-does-not-exist"])
        self.issues: dict[int, dict[str, Any]] = {}
        self.log: dict[int, list[dict[str, Any]]] = {}
        self.talk: dict[int, list[dict[str, Any]]] = {}
        self.names: set[str] = set()
        self.changes: list[str] = []
        self.broken: str | None = None
        """A pattern for changes that fail"""

    def add(self, title: str, body: str, login: str = "stranger", **more: Any) -> int:
        number = len(self.issues) + 1
        self.issues[number] = {
            "number": number,
            "title": title,
            "body": body,
            "state": "open",
            "locked": False,
            "user": {"login": login, "type": "User"},
            "labels": [],
            **more,
        }
        self.log[number] = []
        self.talk[number] = []
        return number

    def label(self, number: int, name: str, login: str = OWNER) -> None:
        if name not in self.label_list(number):
            self.issues[number]["labels"].append({"name": name})
        self.log[number].append(self.event("labeled", name, login))

    def unlabel(self, number: int, name: str, login: str = OWNER) -> None:
        kept = [label for label in self.issues[number]["labels"] if label["name"] != name]
        self.issues[number]["labels"] = kept
        self.log[number].append(self.event("unlabeled", name, login))

    def label_list(self, number: int) -> list[str]:
        return [label["name"] for label in self.issues[number]["labels"]]

    @staticmethod
    def event(name: str, label: str, login: str) -> dict[str, Any]:
        return {"event": name, "label": {"name": label}, "actor": {"login": login}}

    def call(self, method: str, path: str, body: Any = None, pages: bool = False) -> Any:
        if method != "GET":
            if self.broken and re.search(self.broken, f"{method} {path}"):
                raise GitHubError(f"GitHub refused {method} {path} (status 502)")
            self.changes.append(f"{method} {path}")
        if path.startswith("issues?"):
            wanted = re.search(r"labels=([\w-]+)", path)
            return [
                issue
                for issue in self.issues.values()
                if ("state=all" in path or issue["state"] == "open")
                and (not wanted or wanted[1] in self.label_list(issue["number"]))
            ]
        if path.startswith("labels"):
            if method == "POST":
                self.names.add(body["name"])
            return [{"name": name} for name in self.names]
        if path == "issues" and method == "POST":
            number = self.add(body["title"], body["body"], OWNER)
            for name in body["labels"]:
                self.label(number, name)
            return self.issues[number]

        found = re.fullmatch(r"issues/(\d+)(?:/(\w+))?(?:\?.*)?", path)
        assert found, path
        number, part = int(found[1]), found[2]
        match method, part:
            case "GET", None:
                return self.issues[number]
            case "GET", "events":
                return self.log[number]
            case "GET", "comments":
                return self.talk[number]
            case "POST", "labels":
                for name in body["labels"]:
                    self.label(number, name)
            case "POST", "comments":
                self.talk[number].append({"body": body["body"], "user": {"login": OWNER}})
            case "PATCH", None:
                self.issues[number] |= body
            case "PUT", "lock":
                self.issues[number]["locked"] = True
            case _:
                raise AssertionError(f"A round must never call {method} {path}")
        return None


class FakeService(Service):
    def __init__(self) -> None:
        self.stored: dict[str, dict[str, Any]] = {}
        self.broken = False
        super().__init__("form.example", TOKEN, httpx.MockTransport(self.answer))

    def add(self, text: str, kind: str = "other", version: str = "0.1.0") -> str:
        message_id = str(UUID(int=len(self.stored) + 1))
        row = {"id": message_id, "day": "2027-01-01", "type": kind, "message": text}
        self.stored[message_id] = {**row, "version": version, "handled": False}
        return message_id

    def answer(self, request: httpx.Request) -> httpx.Response:
        assert request.url.host == "form.example"
        if self.broken or request.headers["Authorization"] != f"Bearer {TOKEN}":
            return httpx.Response(500, text=f"Something with {TOKEN}")
        _, _, _, *rest = request.url.path.split("/")
        match request.method, rest:
            case "GET", []:
                rows = [row for row in self.stored.values() if not row["handled"]]
                keys = ("id", "day", "type", "message", "version")
                return httpx.Response(
                    200, json={"messages": [{k: r[k] for k in keys} for r in rows]}
                )
            case "POST", [name, "handled"]:
                self.stored[name]["handled"] = True
            case "DELETE", [name]:
                del self.stored[name]
            case _:
                raise AssertionError(f"Unknown request: {request.method} {request.url.path}")
        return httpx.Response(200, json={"message": "Done."})
