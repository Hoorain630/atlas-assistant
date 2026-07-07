"""Encrypted secret storage: OS keyring first, encrypted file fallback.

Nothing sensitive is stored in plaintext by this module:

- **Keyring backend** (preferred): secrets live in the OS credential store
  (Windows Credential Manager here), encrypted at rest by the OS and bound
  to the user account.
- **Encrypted-file fallback**: secrets are Fernet-encrypted in
  ``data/secrets/secrets.enc``. The encryption key must live somewhere,
  so it sits next to it (``secrets.key``, tightened permissions) - weaker
  than the keyring (same-user malware can read both files), which is why
  this backend warns on use and is only a fallback.

Resolution order for provider API keys: process environment (which
includes ``.env``) first for compatibility, then the secret store. Storing
keys with ``assistant secrets set NAME`` and deleting them from ``.env``
removes the last plaintext copy.
"""

from __future__ import annotations

import contextlib
import json
import os
from pathlib import Path
from typing import Protocol, runtime_checkable

from loguru import logger

from assistant.core.errors import AssistantError

DEFAULT_SERVICE = "atlas-assistant"


class SecretStoreError(AssistantError):
    """A secret backend is unavailable or an operation on it failed."""


@runtime_checkable
class SecretStore(Protocol):
    """Minimal contract every secret backend implements."""

    name: str

    def get_secret(self, key: str) -> str | None: ...

    def set_secret(self, key: str, value: str) -> None: ...

    def delete_secret(self, key: str) -> None: ...


class KeyringSecretStore:
    """Secrets in the OS credential store via the ``keyring`` library."""

    name = "keyring"

    def __init__(self, service: str = DEFAULT_SERVICE) -> None:
        import keyring
        from keyring.backends.fail import Keyring as FailKeyring

        backend = keyring.get_keyring()
        if isinstance(backend, FailKeyring):
            raise SecretStoreError("no usable OS keyring backend is available")
        self._keyring = keyring
        self._service = service
        logger.debug("Keyring secret store using backend: {}", type(backend).__name__)

    def get_secret(self, key: str) -> str | None:
        try:
            return self._keyring.get_password(self._service, key)
        except Exception as exc:
            raise SecretStoreError(f"keyring read failed for '{key}': {exc}") from exc

    def set_secret(self, key: str, value: str) -> None:
        try:
            self._keyring.set_password(self._service, key, value)
        except Exception as exc:
            raise SecretStoreError(f"keyring write failed for '{key}': {exc}") from exc

    def delete_secret(self, key: str) -> None:
        from keyring.errors import PasswordDeleteError

        try:
            self._keyring.delete_password(self._service, key)
        except PasswordDeleteError:
            return  # deleting a missing secret is a no-op
        except Exception as exc:
            raise SecretStoreError(f"keyring delete failed for '{key}': {exc}") from exc


class EncryptedFileSecretStore:
    """Fernet-encrypted JSON file; fallback when no keyring exists."""

    name = "encrypted-file"

    def __init__(self, directory: Path) -> None:
        self._data_path = directory / "secrets.enc"
        self._key_path = directory / "secrets.key"
        self._warned = False

    def get_secret(self, key: str) -> str | None:
        return self._load().get(key)

    def set_secret(self, key: str, value: str) -> None:
        secrets = self._load()
        secrets[key] = value
        self._save(secrets)

    def delete_secret(self, key: str) -> None:
        secrets = self._load()
        if key in secrets:
            del secrets[key]
            self._save(secrets)

    def _fernet(self) -> object:
        from cryptography.fernet import Fernet

        self._data_path.parent.mkdir(parents=True, exist_ok=True)
        if not self._key_path.exists():
            key = Fernet.generate_key()
            self._key_path.write_bytes(key)
            # Best-effort on POSIX; a no-op on Windows (ACL-based, not chmod).
            with contextlib.suppress(OSError):
                os.chmod(self._key_path, 0o600)
            logger.info("Generated new secrets encryption key at {}", self._key_path)
        if not self._warned:
            self._warned = True
            logger.warning(
                "Using the encrypted-file secret store; the key lives at {} - "
                "prefer the OS keyring where available",
                self._key_path,
            )
        return Fernet(self._key_path.read_bytes())

    def _load(self) -> dict[str, str]:
        from cryptography.fernet import InvalidToken

        fernet = self._fernet()
        if not self._data_path.exists():
            return {}
        try:
            plaintext = fernet.decrypt(self._data_path.read_bytes())  # type: ignore[attr-defined]
        except InvalidToken as exc:
            raise SecretStoreError(
                f"cannot decrypt {self._data_path} - wrong or replaced key file?"
            ) from exc
        data: dict[str, str] = json.loads(plaintext.decode("utf-8"))
        return data

    def _save(self, secrets: dict[str, str]) -> None:
        fernet = self._fernet()
        payload = json.dumps(secrets).encode("utf-8")
        self._data_path.write_bytes(fernet.encrypt(payload))  # type: ignore[attr-defined]
        with contextlib.suppress(OSError):
            os.chmod(self._data_path, 0o600)


def create_secret_store(
    *,
    backend: str = "auto",
    directory: Path,
    service: str = DEFAULT_SERVICE,
) -> SecretStore:
    """Build the configured backend; ``auto`` prefers the OS keyring.

    Raises:
        SecretStoreError: ``backend="keyring"`` was demanded but unusable.
    """
    if backend in ("auto", "keyring"):
        try:
            store: SecretStore = KeyringSecretStore(service)
            logger.debug("Secret store: OS keyring (service '{}')", service)
            return store
        except (SecretStoreError, ImportError):
            if backend == "keyring":
                raise
            logger.warning("OS keyring unavailable; using the encrypted-file fallback")
    return EncryptedFileSecretStore(directory)


_default_store: SecretStore | None = None


def configure_default_store(store: SecretStore | None) -> None:
    """Set the process-wide store used by :func:`resolve_api_key`."""
    global _default_store
    _default_store = store


def resolve_api_key(name: str) -> str | None:
    """Resolve a provider API key: environment first, then the secret store."""
    value = os.environ.get(name)
    if value:
        return value
    if _default_store is None:
        return None
    try:
        return _default_store.get_secret(name)
    except SecretStoreError:
        logger.opt(exception=True).warning("Secret store lookup failed for '{}'", name)
        return None
