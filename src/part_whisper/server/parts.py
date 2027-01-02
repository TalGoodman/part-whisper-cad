"""The saved parts of the user: one JSON file per part, next to the settings.

The recipe is the truth. The picture and the size only help to recognise a part in the list, and
everything is built, measured and checked again after opening. Every change happens under a lock,
because several windows and several copies of the program may use the same folder.
"""

from __future__ import annotations

import contextlib
import logging
import os
import re
import stat
import sys
import tempfile
import time
import uuid
from collections.abc import Iterator
from contextlib import contextmanager
from datetime import UTC, datetime
from pathlib import Path
from typing import Annotated, Any, Literal

from pydantic import AfterValidator, AwareDatetime, ValidationError
from pydantic_core import from_json

from part_whisper.recipe.schema import Recipe
from part_whisper.server.models import (
    Message,
    Picture,
    SavedPart,
    SavedPartInfo,
    SavedParts,
    SavePartRequest,
    SizeMm,
    Version,
)
from part_whisper.server.opened import honest_recipe
from part_whisper.server.report import checked_png

if sys.platform == "win32":
    import msvcrt
else:
    import fcntl

log = logging.getLogger(__name__)

MAX_PARTS = 200
"""The list reads every file once after a start. A virus scanner can need 15 ms for each."""
MAX_FILE = 1_500_000
"""Bytes per file. A usual part with its picture has less than 50,000."""
DELETED_KEPT = 3600.0
"""Seconds in which a deleted part can be brought back"""
LOCK_WAIT = 10.0
FORMAT = 1
RECIPE_VERSION = 1

_ID = re.compile(r"[0-9a-f]{32}", re.ASCII)
_PART, _DELETED, _HALF = ".json", ".deleted", ".tmp"


class PartsError(Exception):
    """Something the user has to know, in words for them."""

    def __init__(self, status: int, message: str, code: str) -> None:
        super().__init__(message)
        self.status = status
        self.code = code


class UnreadableFile(Exception):
    """This file can't be used. It stays as it is."""


class SavedFile(Message):
    """What is inside a file. The id is the name of the file and nothing else."""

    format: Literal[1] = FORMAT
    saved_at: AwareDatetime
    version: Version
    size_mm: SizeMm | None = None
    picture: Picture | None = None
    recipe: Annotated[Recipe, AfterValidator(honest_recipe)]


def _missing() -> PartsError:
    return PartsError(404, "This saved part does not exist any more.", "not_found")


def _is_newer(data: Any) -> bool:
    if not isinstance(data, dict):
        return False
    recipe = data.get("recipe")
    version = recipe.get("schema_version") if isinstance(recipe, dict) else None
    return any(
        type(found) is int and found > known
        for found, known in ((data.get("format"), FORMAT), (version, RECIPE_VERSION))
    )


def _read(path: Path) -> SavedFile:
    name = path.name
    try:
        facts = path.lstat()
        if not stat.S_ISREG(facts.st_mode):
            raise UnreadableFile(f"{name} is not a normal file, so it is not shown.")
        if facts.st_size > MAX_FILE:
            raise UnreadableFile(f"The file {name} is too large, so this part is not shown.")
        raw = path.read_bytes()
    except FileNotFoundError:
        raise _missing() from None
    except OSError:
        raise UnreadableFile(f"The file {name} can't be read, so this part is not shown.") from None
    newer = False
    try:
        data = from_json(raw)
        newer = _is_newer(data)
        return SavedFile.model_validate(data)
    except (ValidationError, ValueError, RecursionError):
        if newer:
            raise UnreadableFile(
                f"The file {name} comes from a newer version of PartWhisper, so this part is not "
                "shown. Update PartWhisper to open it."
            ) from None
        raise UnreadableFile(
            f"The file {name} is damaged, so this part is not shown. The file was not changed."
        ) from None


def _info(part_id: str, file: SavedFile) -> SavedPartInfo:
    return SavedPartInfo(
        id=part_id,
        name=file.recipe.name,
        description=file.recipe.summary,
        display_unit=file.recipe.display_unit,
        size_mm=file.size_mm,
        saved_at=file.saved_at,
        version=file.version,
        has_picture=file.picture is not None and checked_png(file.picture) is not None,
    )


def _mark(path: Path) -> tuple[int, int, int]:
    """Changes with every save, because each one makes a new file."""
    facts = path.lstat()
    return facts.st_ino, facts.st_mtime_ns, facts.st_size


def _replace(source: Path, target: Path) -> None:
    """Windows refuses this for a moment while a virus scanner or a backup reads the file."""
    for _ in range(20):
        try:
            source.replace(target)
            return
        except PermissionError:
            time.sleep(0.05)
    source.replace(target)


def _try_lock(handle: int) -> bool:
    try:
        if sys.platform == "win32":
            os.lseek(handle, 0, os.SEEK_SET)
            msvcrt.locking(handle, msvcrt.LK_NBLCK, 1)
        else:
            fcntl.flock(handle, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except OSError:
        return False
    return True


def _unlock(handle: int) -> None:
    with contextlib.suppress(OSError):
        if sys.platform == "win32":
            os.lseek(handle, 0, os.SEEK_SET)
            msvcrt.locking(handle, msvcrt.LK_UNLCK, 1)
        else:
            fcntl.flock(handle, fcntl.LOCK_UN)


class PartStore:
    def __init__(self, folder: Path) -> None:
        """`folder` is the one with the settings."""
        self.folder = folder / "parts"
        self._known: dict[str, tuple[tuple[int, int, int], SavedPartInfo]] = {}

    # ------------------------------------------------------------------ what the server calls

    def all(self) -> SavedParts:
        """Newest first. A file that can't be used is named, and the others are still shown."""
        found: list[SavedPartInfo] = []
        problems: list[str] = []
        if not self.folder.is_dir():
            if self.folder.exists():
                problems.append("The folder with your parts can't be read.")
            return SavedParts(parts=[], problems=problems, limit=MAX_PARTS)
        with self._locked():
            self._clean_up()
            known = {}
            for path in self._files(_PART):
                before = self._known.get(path.stem)
                try:
                    mark = _mark(path)
                    if before and before[0] == mark:
                        info = before[1]
                    else:
                        info = _info(path.stem, _read(path))
                except UnreadableFile as problem:
                    problems.append(str(problem))
                    continue
                except (FileNotFoundError, PartsError):
                    continue  # taken away by somebody else just now
                known[path.stem] = (mark, info)
                found.append(info)
            self._known = known
        found.sort(key=lambda info: (info.saved_at, info.id), reverse=True)
        return SavedParts(parts=found, problems=problems, limit=MAX_PARTS)

    def get(self, part_id: str) -> SavedPart:
        file = self._load(part_id)
        return SavedPart(info=_info(part_id, file), recipe=file.recipe)

    def picture(self, part_id: str) -> str | None:
        """As base64. None when the part has no picture that can be shown."""
        picture = self._load(part_id).picture
        return checked_png(picture) if picture else None

    def add(self, wish: SavePartRequest) -> SavedPartInfo:
        with self._locked():
            self._check_room()
            return self._write(uuid.uuid4().hex, wish, version=1)

    def update(self, part_id: str, wish: SavePartRequest) -> SavedPartInfo:
        """Refused when somebody else saved the part after this window opened or saved it."""
        path = self._path(part_id, _PART)
        with self._locked():
            try:
                version = _read(path).version
            except UnreadableFile as problem:
                raise PartsError(400, str(problem), "unreadable") from None
            if wish.version is not None and wish.version != version:
                raise PartsError(409, "This part was saved in another window.", "changed")
            return self._write(part_id, wish, version + 1)

    def delete(self, part_id: str) -> None:
        """The file only gets another name at first, so that the part can come back."""
        path = self._path(part_id, _PART)
        with self._locked():
            if not path.exists():
                raise _missing()
            self._clean_up()
            os.utime(path)
            _replace(path, self._path(part_id, _DELETED))

    def restore(self, part_id: str) -> SavedPartInfo:
        path = self._path(part_id, _PART)
        with self._locked():
            if not path.exists():
                deleted = self._path(part_id, _DELETED)
                if not deleted.exists():
                    raise PartsError(404, "This part can't be brought back any more.", "not_found")
                self._check_room()
                _replace(deleted, path)
        return self.get(part_id).info

    # ------------------------------------------------------------------ files

    def _path(self, part_id: str, ending: str) -> Path:
        """The only place where a file name is made. Nothing else than an id of ours gets in."""
        if not _ID.fullmatch(part_id):
            raise _missing()
        return self.folder / f"{part_id}{ending}"

    def _files(self, ending: str) -> list[Path]:
        return [
            path
            for path in self.folder.iterdir()
            if path.suffix == ending and _ID.fullmatch(path.stem)
        ]

    def _load(self, part_id: str) -> SavedFile:
        path = self._path(part_id, _PART)
        if not self.folder.is_dir():
            raise _missing()
        with self._locked():
            try:
                return _read(path)
            except UnreadableFile as problem:
                raise PartsError(400, str(problem), "unreadable") from None

    def _check_room(self) -> None:
        if len(self._files(_PART)) >= MAX_PARTS:
            raise PartsError(
                400,
                f"You have {MAX_PARTS} saved parts, and that is the most that fit. Delete one that "
                "you no longer need, then save again.",
                "library_full",
            )

    def _write(self, part_id: str, wish: SavePartRequest, version: int) -> SavedPartInfo:
        """Write a new file first and then replace the old one, so a crash leaves no half file."""
        file = SavedFile(
            saved_at=datetime.now(UTC),
            version=version,
            size_mm=wish.size_mm,
            picture=checked_png(wish.picture) if wish.picture else None,
            recipe=wish.recipe,
        )
        data = file.model_dump_json(indent=1).encode()
        if len(data) > MAX_FILE:
            raise PartsError(413, "This part is too large to be saved.", "too_large")
        handle, name = tempfile.mkstemp(dir=self.folder, prefix="part-", suffix=_HALF)
        try:
            with os.fdopen(handle, "wb") as half:
                half.write(data)
                half.flush()
                os.fsync(half.fileno())
            target = self._path(part_id, _PART)
            _replace(Path(name), target)
        except OSError:
            Path(name).unlink(missing_ok=True)
            raise
        info = _info(part_id, file)
        self._known[part_id] = (_mark(target), info)
        return info

    def _clean_up(self) -> None:
        """Remove deleted parts whose time is over, and half files after a crash."""
        old = time.time() - DELETED_KEPT
        for path in [*self._files(_DELETED), *self.folder.glob(f"part-*{_HALF}")]:
            with contextlib.suppress(OSError):
                if path.lstat().st_mtime < old:
                    path.unlink()

    @contextmanager
    def _locked(self) -> Iterator[None]:
        """One at a time, also between two copies of the program. A crash frees the lock."""
        try:
            self.folder.mkdir(parents=True, exist_ok=True)
            handle = os.open(self.folder / "lock", os.O_RDWR | os.O_CREAT, 0o600)
            try:
                end = time.monotonic() + LOCK_WAIT
                while not _try_lock(handle):
                    if time.monotonic() > end:
                        raise PartsError(
                            503, "Your saved parts are in use. Please try again.", "busy"
                        )
                    time.sleep(0.01)
                try:
                    yield
                finally:
                    _unlock(handle)
            finally:
                os.close(handle)
        except OSError:
            log.exception("The folder with the saved parts can't be used")
            raise PartsError(
                500,
                "The folder with your saved parts can't be used. Check that the disk has room and "
                "that PartWhisper may write there.",
                "no_folder",
            ) from None
