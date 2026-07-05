"""Capability registry: multi-provider, versioned, enable/disable-able.

Plugins expose *capabilities* (``filesystem.delete``, ``browser.open_url``),
never Python functions. Several providers may implement the same capability;
**only the registry decides which one fulfils an instruction** — producers
(AI, agents, workflows) never see provider identities.
"""

from __future__ import annotations

from dataclasses import dataclass, field

from atlas.core.errors import ExecutionError
from atlas.core.logging import get_logger
from atlas.execution.gateway import ActionExecutor
from atlas.execution.registry import CapabilityDescriptor


def _version_key(version: str) -> tuple[int, ...]:
    """Sortable key for dotted versions; malformed versions sort lowest."""
    try:
        return tuple(int(part) for part in version.split("."))
    except ValueError:
        return (-1,)


@dataclass(slots=True)
class CapabilityBinding:
    """One provider's registration of one capability."""

    descriptor: CapabilityDescriptor
    provider_id: str
    executor: ActionExecutor | None = None
    """None marks a declared-but-unexecutable capability (metadata only)."""
    version: str = "1.0.0"
    priority: int = 0
    """Among enabled providers of one capability, highest priority wins;
    version breaks ties."""
    enabled: bool = True
    metadata: dict[str, str] = field(default_factory=dict)


class AtlasCapabilityRegistry:
    """Registry of everything Atlas can do, and who can do it.

    Satisfies :class:`atlas.execution.registry.CapabilityRegistry` and extends
    it with multi-provider binding, versioning, and enable/disable.
    """

    def __init__(self) -> None:
        """Create an empty registry."""
        self._bindings: dict[str, dict[str, CapabilityBinding]] = {}
        self._logger = get_logger("runtime.capabilities")

    # -- extended (runtime-internal) API ------------------------------------

    def bind(
        self,
        descriptor: CapabilityDescriptor,
        executor: ActionExecutor | None,
        *,
        provider_id: str = "builtin",
        version: str = "1.0.0",
        priority: int = 0,
        enabled: bool = True,
    ) -> CapabilityBinding:
        """Register ``provider_id`` as an implementation of ``descriptor``.

        Raises:
            ExecutionError: If this provider already registered this capability.
        """
        providers = self._bindings.setdefault(descriptor.name, {})
        if provider_id in providers:
            raise ExecutionError(
                f"Provider {provider_id!r} already registered capability {descriptor.name!r}"
            )
        binding = CapabilityBinding(
            descriptor=descriptor,
            provider_id=provider_id,
            executor=executor,
            version=version,
            priority=priority,
            enabled=enabled,
        )
        providers[provider_id] = binding
        self._logger.info(
            "Capability %s v%s registered by provider %s (%s)",
            descriptor.name,
            version,
            provider_id,
            descriptor.permission_class.value,
        )
        return binding

    def unbind(self, name: str, provider_id: str | None = None) -> None:
        """Remove one provider's binding, or all bindings of ``name``."""
        providers = self._bindings.get(name)
        if not providers:
            return
        if provider_id is None:
            del self._bindings[name]
        else:
            providers.pop(provider_id, None)
            if not providers:
                del self._bindings[name]
        self._logger.info("Capability %s unbound (provider=%s)", name, provider_id or "*")

    def resolve(self, name: str) -> CapabilityBinding | None:
        """Select the provider that fulfils ``name`` right now.

        Only enabled bindings with an executor are candidates; the highest
        (priority, version) wins. Returns None when nothing can execute it.
        """
        candidates = [
            binding
            for binding in self._bindings.get(name, {}).values()
            if binding.enabled and binding.executor is not None
        ]
        if not candidates:
            return None
        return max(candidates, key=lambda b: (b.priority, _version_key(b.version)))

    def set_enabled(self, name: str, provider_id: str, *, enabled: bool) -> None:
        """Enable/disable one provider's binding.

        Raises:
            ExecutionError: If the capability/provider pair is unknown.
        """
        binding = self._bindings.get(name, {}).get(provider_id)
        if binding is None:
            raise ExecutionError(f"No binding for capability {name!r} by provider {provider_id!r}")
        binding.enabled = enabled
        self._logger.info(
            "Capability %s (provider %s) %s",
            name,
            provider_id,
            "enabled" if enabled else "disabled",
        )

    def providers_for(self, name: str) -> list[CapabilityBinding]:
        """All bindings of ``name`` (diagnostics / plugin manager UI)."""
        return list(self._bindings.get(name, {}).values())

    # -- CapabilityRegistry protocol ----------------------------------------

    def get(self, name: str) -> CapabilityDescriptor | None:
        """Descriptor of the currently-resolvable binding (None if unexecutable).

        Security note: a disabled or executor-less capability returns None on
        purpose — downstream permission checks fail closed on it.
        """
        binding = self.resolve(name)
        return binding.descriptor if binding is not None else None

    def list_all(self) -> list[CapabilityDescriptor]:
        """Every registered descriptor across all providers."""
        return [
            binding.descriptor
            for providers in self._bindings.values()
            for binding in providers.values()
        ]

    def register(self, descriptor: CapabilityDescriptor) -> None:
        """Protocol-compat metadata-only registration (no executor).

        The capability becomes visible in listings but cannot execute until a
        provider binds an executor via :meth:`bind`.
        """
        self.bind(descriptor, None, provider_id="declared")

    def deregister(self, name: str) -> None:
        """Remove all bindings of ``name`` (unknown names are a no-op)."""
        self.unbind(name, None)
