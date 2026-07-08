"""Data/service layer behind the admin screens.

Keeps the widgets thin and testable: everything they read or write goes
through :class:`AdminData`, which wraps the container's capabilities plus the
secret store, config editor, audit log, and log directory.
"""

from __future__ import annotations

import os
from dataclasses import dataclass, field
from pathlib import Path

from loguru import logger

from assistant.core.config import DEFAULT_CONFIG_PATH
from assistant.core.config_editor import ConfigEditor
from assistant.core.container import Container
from assistant.desktop.audit_read import AuditEntry, read_audit
from assistant.models.memory import MemoryItem
from assistant.security.secrets import SecretStore, SecretStoreError, create_secret_store


@dataclass(frozen=True)
class PluginInfo:
    name: str
    permissions: tuple[str, ...]
    risk: str
    description: str
    enabled: bool


@dataclass(frozen=True)
class ShortTermRow:
    session_title: str
    seq: int
    role: str
    content: str
    message_id: str


@dataclass(frozen=True)
class DashboardStats:
    provider: str
    model: str
    long_term_count: int
    session_count: int
    plugin_count: int
    plugins: tuple[str, ...] = ()
    recent_audit: tuple[AuditEntry, ...] = field(default_factory=tuple)


class AdminData:
    """Everything the admin screens read and write, in one place."""

    def __init__(self, container: Container) -> None:
        self._c = container
        self._settings = container.settings
        self._store: SecretStore | None = None
        try:
            self._store = create_secret_store(
                backend=self._settings.security.secrets_backend,
                directory=self._settings.data_dir / "secrets",
            )
        except SecretStoreError:
            logger.opt(exception=True).warning("Secret store unavailable in the admin UI")

        config_path = Path(os.environ.get("ASSISTANT_CONFIG_FILE", str(DEFAULT_CONFIG_PATH)))
        self._config = ConfigEditor(config_path)

    # -- paths for the logs viewer -------------------------------------------

    @property
    def audit_path(self) -> Path:
        return self._c.audit.path

    @property
    def log_dir(self) -> Path:
        return self._settings.logging.directory

    # -- dashboard -----------------------------------------------------------

    async def dashboard(self) -> DashboardStats:
        default = self._settings.llm.default
        providers = self._settings.llm.providers
        model = providers[default].model if default in providers else "?"
        long_term = await self._c.long_term.count() if self._c.long_term is not None else 0
        sessions = await self._c.sessions.list_recent(limit=1000)
        plugins = self._c.plugins.names
        return DashboardStats(
            provider=default,
            model=model,
            long_term_count=long_term,
            session_count=len(sessions),
            plugin_count=len(plugins),
            plugins=plugins,
            recent_audit=tuple(read_audit(self.audit_path, limit=8)),
        )

    # -- settings ------------------------------------------------------------

    def profiles(self) -> list[str]:
        return self._config.profiles()

    def active_profile(self) -> str:
        return self._config.active_profile()

    def providers(self) -> dict[str, str]:
        """Provider name -> model."""
        return {name: cfg.model for name, cfg in self._settings.llm.providers.items()}

    def default_provider(self) -> str:
        return self._settings.llm.default

    def secret_keys(self) -> list[str]:
        keys = {
            cfg.api_key_env
            for cfg in self._settings.llm.providers.values()
            if cfg.api_key_env
        }
        keys.add(self._settings.voice.tts_api_key_env)
        keys.add(self._settings.voice.picovoice_key_env)
        return sorted(keys)

    def secret_status(self) -> dict[str, bool]:
        """Key name -> whether a value is present (env or secret store)."""
        status: dict[str, bool] = {}
        for key in self.secret_keys():
            present = bool(os.environ.get(key))
            if not present and self._store is not None:
                try:
                    present = bool(self._store.get_secret(key))
                except SecretStoreError:
                    present = False
            status[key] = present
        return status

    def set_secret(self, name: str, value: str) -> None:
        if self._store is None:
            raise SecretStoreError("no secret store is available")
        self._store.set_secret(name, value)

    def apply_config(
        self,
        *,
        active_profile: str,
        default_provider: str,
        provider_models: dict[str, str] | None = None,
    ) -> None:
        """Persist settings to config.yaml (takes effect on next launch)."""
        self._config.set_active_profile(active_profile)
        self._config.set_default_provider(default_provider)
        for provider, model in (provider_models or {}).items():
            self._config.set_provider_model(provider, model)
        self._config.save()

    # -- plugins -------------------------------------------------------------

    def plugins(self) -> list[PluginInfo]:
        infos: list[PluginInfo] = []
        for name in self._c.plugins.names:
            plugin = self._c.plugins.get(name)
            meta = plugin.metadata if plugin is not None else None
            infos.append(
                PluginInfo(
                    name=name,
                    permissions=tuple(meta.permissions) if meta else (),
                    risk=meta.risk if meta else "?",
                    description=meta.description if meta else "",
                    enabled=True,
                )
            )
        for name in self._settings.plugins.disabled:
            infos.append(
                PluginInfo(name=name, permissions=(), risk="?", description="", enabled=False)
            )
        infos.sort(key=lambda info: info.name)
        return infos

    def set_plugins_disabled(self, disabled: list[str]) -> None:
        self._config.set_plugins_disabled(sorted(set(disabled)))
        self._config.save()

    # -- memory --------------------------------------------------------------

    async def short_term(self, query: str = "", *, max_rows: int = 200) -> list[ShortTermRow]:
        needle = query.strip().lower()
        rows: list[ShortTermRow] = []
        for session in await self._c.sessions.list_recent(limit=30):
            for message in await self._c.messages.list_after(session.id):
                if not message.content.strip():
                    continue
                if needle and needle not in message.content.lower():
                    continue
                rows.append(
                    ShortTermRow(
                        session_title=session.title or session.id[:8],
                        seq=message.seq,
                        role=message.role,
                        content=message.content,
                        message_id=message.id,
                    )
                )
                if len(rows) >= max_rows:
                    return rows
        return rows

    async def long_term(self, query: str = "", *, limit: int = 200) -> list[MemoryItem]:
        if self._c.long_term is None:
            return []
        if query.strip():
            recalled = await self._c.long_term.recall(query, limit=limit)
            return [hit.item for hit in recalled]
        return await self._c.long_term.list_all(limit=limit)

    async def delete_message(self, message_id: str) -> None:
        await self._c.messages.delete(message_id)

    async def delete_long_term(self, item_id: str) -> bool:
        if self._c.long_term is None:
            return False
        return await self._c.long_term.delete(item_id)

    # -- logs ----------------------------------------------------------------

    def recent_audit(self, limit: int = 100) -> list[AuditEntry]:
        return read_audit(self.audit_path, limit=limit)
