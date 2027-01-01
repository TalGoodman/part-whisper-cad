"""The user's own API keys: in the credential store of the computer, or in environment variables.

A key is only ever handed to the provider it belongs to. No message of this module contains a key,
and errors of the credential store are replaced, because they could hold one.
"""

from __future__ import annotations

import os
from typing import Literal

import keyring
from keyring.errors import KeyringError, PasswordDeleteError

KeyProvider = Literal["anthropic", "openai_compatible"]

SERVICE = "part-whisper"
VARIABLES: dict[KeyProvider, str] = {
    "anthropic": "ANTHROPIC_API_KEY",
    "openai_compatible": "PART_WHISPER_OPENAI_COMPATIBLE_KEY",
}
"""The second name is our own on purpose: OPENAI_API_KEY must not go to any address a user types."""


class KeyStoreError(RuntimeError):
    """The credential store can't be used. The message is written for the user."""


def save(provider: KeyProvider, key: str) -> None:
    key = key.strip()
    if not key or not key.isascii() or not key.isprintable() or " " in key:
        raise KeyStoreError("This does not look like a key. Copy it again without spaces.")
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


def exists(provider: KeyProvider) -> bool:
    return get(provider) is not None


def get(provider: KeyProvider) -> str | None:
    """The key, for the provider code only. Never log it or put it into a result."""
    try:
        key = keyring.get_password(SERVICE, provider)
    except (KeyringError, OSError, ValueError):
        key = None
    return key or os.environ.get(VARIABLES[provider], "").strip() or None


def _no_store(provider: KeyProvider) -> str:
    return (
        "The credential store of this computer can't be used. "
        f"Set the environment variable {VARIABLES[provider]} instead and start PartWhisper again."
    )
