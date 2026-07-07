"""Secret store tests: encrypted-file backend, no plaintext, env precedence."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from assistant.security.secrets import (
    EncryptedFileSecretStore,
    SecretStoreError,
    configure_default_store,
    resolve_api_key,
)


def test_encrypted_file_roundtrip(tmp_path: Path) -> None:
    store = EncryptedFileSecretStore(tmp_path)
    assert store.get_secret("ANTHROPIC_API_KEY") is None

    store.set_secret("ANTHROPIC_API_KEY", "sk-ant-secret-123")
    assert store.get_secret("ANTHROPIC_API_KEY") == "sk-ant-secret-123"

    store.delete_secret("ANTHROPIC_API_KEY")
    assert store.get_secret("ANTHROPIC_API_KEY") is None


def test_secret_value_is_never_stored_in_plaintext(tmp_path: Path) -> None:
    store = EncryptedFileSecretStore(tmp_path)
    store.set_secret("OPENAI_API_KEY", "sk-plaintext-would-be-bad")

    blob = (tmp_path / "secrets.enc").read_bytes()
    assert b"sk-plaintext-would-be-bad" not in blob
    assert b"OPENAI_API_KEY" not in blob  # the whole JSON is encrypted
    with pytest.raises(json.JSONDecodeError):
        json.loads(blob)  # it is ciphertext, not JSON


def test_persists_across_instances_and_survives_restart(tmp_path: Path) -> None:
    EncryptedFileSecretStore(tmp_path).set_secret("GROQ_API_KEY", "gsk-persisted")
    # A fresh instance reads the same key file + data file.
    assert EncryptedFileSecretStore(tmp_path).get_secret("GROQ_API_KEY") == "gsk-persisted"


def test_wrong_key_file_fails_loudly(tmp_path: Path) -> None:
    EncryptedFileSecretStore(tmp_path).set_secret("K", "v")
    # Simulate a replaced/rotated key: ciphertext no longer matches.
    from cryptography.fernet import Fernet

    (tmp_path / "secrets.key").write_bytes(Fernet.generate_key())
    with pytest.raises(SecretStoreError, match="cannot decrypt"):
        EncryptedFileSecretStore(tmp_path).get_secret("K")


def test_resolve_api_key_prefers_environment(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    store = EncryptedFileSecretStore(tmp_path)
    store.set_secret("ANTHROPIC_API_KEY", "from-store")
    configure_default_store(store)
    try:
        # Env wins when present...
        monkeypatch.setenv("ANTHROPIC_API_KEY", "from-env")
        assert resolve_api_key("ANTHROPIC_API_KEY") == "from-env"
        # ...store is the fallback when it is not.
        monkeypatch.delenv("ANTHROPIC_API_KEY")
        assert resolve_api_key("ANTHROPIC_API_KEY") == "from-store"
        # Unknown key: None (not an error).
        assert resolve_api_key("NOPE_API_KEY") is None
    finally:
        configure_default_store(None)


def test_resolve_api_key_without_store_returns_env_or_none(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    configure_default_store(None)
    monkeypatch.delenv("SOME_KEY", raising=False)
    assert resolve_api_key("SOME_KEY") is None
    monkeypatch.setenv("SOME_KEY", "x")
    assert resolve_api_key("SOME_KEY") == "x"
