"""AdminData: plugin listing and secret status against a fake container."""

from __future__ import annotations

from pathlib import Path
from types import SimpleNamespace

import pytest

from assistant.desktop.admin_data import AdminData


class _Meta:
    permissions = ("system.files",)
    risk = "dangerous"
    description = "file operations"


class _Plugin:
    metadata = _Meta()


class _Registry:
    @property
    def names(self) -> tuple[str, ...]:
        return ("file_ops", "calculator")

    def get(self, name: str) -> _Plugin:
        return _Plugin()


def _container(tmp_path: Path) -> SimpleNamespace:
    settings = SimpleNamespace(
        llm=SimpleNamespace(
            default="groq",
            providers={
                "groq": SimpleNamespace(model="llama-3.3", api_key_env="GROQ_API_KEY"),
                "gemini": SimpleNamespace(model="gemini-flash", api_key_env="GEMINI_API_KEY"),
            },
        ),
        plugins=SimpleNamespace(disabled=("shell",)),
        voice=SimpleNamespace(
            tts_api_key_env="CARTESIA_API_KEY", picovoice_key_env="PICOVOICE_ACCESS_KEY"
        ),
        security=SimpleNamespace(secrets_backend="file"),
        data_dir=tmp_path,
        logging=SimpleNamespace(directory=tmp_path / "logs"),
    )
    return SimpleNamespace(
        settings=settings,
        plugins=_Registry(),
        long_term=None,
        audit=SimpleNamespace(path=tmp_path / "audit.jsonl"),
    )


@pytest.fixture
def admin(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> AdminData:
    monkeypatch.setenv("ASSISTANT_CONFIG_FILE", str(tmp_path / "config.yaml"))
    return AdminData(_container(tmp_path))  # type: ignore[arg-type]


def test_plugins_lists_enabled_and_disabled(admin: AdminData) -> None:
    infos = {info.name: info for info in admin.plugins()}
    assert set(infos) == {"file_ops", "calculator", "shell"}
    assert infos["file_ops"].enabled is True
    assert infos["file_ops"].permissions == ("system.files",)
    assert infos["file_ops"].risk == "dangerous"
    assert infos["shell"].enabled is False  # from settings.plugins.disabled


def test_secret_keys_from_providers_and_voice(admin: AdminData) -> None:
    assert admin.secret_keys() == [
        "CARTESIA_API_KEY",
        "GEMINI_API_KEY",
        "GROQ_API_KEY",
        "PICOVOICE_ACCESS_KEY",
    ]


def test_secret_status_reflects_env(admin: AdminData, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("GROQ_API_KEY", "gsk_x")
    for absent in ("GEMINI_API_KEY", "CARTESIA_API_KEY", "PICOVOICE_ACCESS_KEY"):
        monkeypatch.delenv(absent, raising=False)
    status = admin.secret_status()
    assert status["GROQ_API_KEY"] is True
    assert status["GEMINI_API_KEY"] is False


def test_set_secret_roundtrips_through_store(admin: AdminData) -> None:
    admin.set_secret("GEMINI_API_KEY", "secret-value")
    assert admin.secret_status()["GEMINI_API_KEY"] is True
