"""The user's own API keys: in the credential store of the computer, or in environment variables.

A key is only ever handed to the provider it belongs to. The key of an OpenAI-compatible service is
stored together with its address, and never given out for another one. No message of this module
contains a key, and errors of the credential store are replaced, because they could hold one.
"""

from __future__ import annotations

import os
from typing import Literal
from urllib.parse import urlsplit

import keyring
from keyring.errors import KeyringError, PasswordDeleteError

KeyProvider = Literal["anthropic", "openai_compatible"]

SERVICE = "part-whisper"
VARIABLES: dict[KeyProvider, str] = {
    "anthropic": "ANTHROPIC_API_KEY",
    "openai_compatible": "PART_WHISPER_OPENAI_COMPATIBLE_KEY",
}
"""The second name is our own on purpose: OPENAI_API_KEY must not go to any address a user types."""
ADDRESS_VARIABLE = "PART_WHISPER_OPENAI_COMPATIBLE_ADDRESS"
"""The address that the second key belongs to. Without it, that key is not used."""


class KeyStoreError(RuntimeError):
    """The credential store can't be used. The message is written for the user."""


def origin(address: str) -> str | None:
    """Protocol, computer and port of an address: the part that decides who receives a key."""
    try:
        parts = urlsplit(address.strip())
        host, port = parts.hostname, parts.port
    except ValueError:
        return None
    if parts.scheme not in {"http", "https"} or not host:
        return None
    return f"{parts.scheme}://{host}:{port or (443 if parts.scheme == 'https' else 80)}"


def save(provider: KeyProvider, key: str, address: str = "") -> None:
    """Store a key. The address is needed for an OpenAI-compatible service only."""
    key = key.strip()
    if not _looks_right(key):
        raise KeyStoreError("This does not look like a key. Copy it again without spaces.")
    if provider == "openai_compatible":
        place = origin(address)
        if place is None:
            raise KeyStoreError("Enter the address of the AI service first. The key belongs to it.")
        key = f"{place} {key}"
    try:
        keyring.set_password(SERVICE, provider, key)
    except (KeyringError, OSError, ValueError):
        raise KeyStoreError(_no_store(provider)) from None


def delete(provider: KeyProvider) -> None:
    """Remove the stored key. A key in an environment variable is not touched."""
    try:
        keyring.delete_password(SERVICE, provider)
    except PasswordDeleteError:
        return
    except (KeyringError, OSError, ValueError):
        raise KeyStoreError(_no_store(provider)) from None


def exists(provider: KeyProvider, address: str = "") -> bool:
    return get(provider, address) is not None


def stored_for() -> str | None:
    """The address that the stored key of the OpenAI-compatible service belongs to."""
    try:
        stored = keyring.get_password(SERVICE, "openai_compatible") or ""
    except (KeyringError, OSError, ValueError):
        return None
    return origin(stored.partition(" ")[0])


def get(provider: KeyProvider, address: str = "") -> str | None:
    """The key, for the provider code only. Never log it or put it into a result.

    For an OpenAI-compatible service: only the key that was stored for this address.
    """
    try:
        stored = keyring.get_password(SERVICE, provider) or ""
    except (KeyringError, OSError, ValueError):
        stored = ""
    from_variable = os.environ.get(VARIABLES[provider], "").strip()
    if provider == "openai_compatible":
        place = origin(address)
        if place is None:
            return None
        belongs_to, _, stored = stored.partition(" ")
        if belongs_to != place:
            stored = ""
        if origin(os.environ.get(ADDRESS_VARIABLE, "")) != place:
            from_variable = ""
    return next((key for key in (stored, from_variable) if _looks_right(key)), None)


def _looks_right(key: str) -> bool:
    return bool(key) and key.isascii() and key.isprintable() and " " not in key


def _no_store(provider: KeyProvider) -> str:
    names = VARIABLES[provider]
    if provider == "openai_compatible":
        names = f"{names} and {ADDRESS_VARIABLE}"
    return (
        "The credential store of this computer can't be used. "
        f"Set the environment variable {names} instead and start PartWhisper again."
    )
