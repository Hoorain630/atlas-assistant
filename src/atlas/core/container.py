"""Minimal typed dependency-injection container.

Constructor injection only: services receive their dependencies when built
by a registered factory. There is no service locator — ``resolve`` is called
in composition roots (application startup, tests), never inside business code.
"""

from __future__ import annotations

from collections.abc import Callable
from typing import Any, TypeVar, cast

from atlas.core.errors import ServiceError

T = TypeVar("T")


class ServiceContainer:
    """Registry mapping interface types to instances or factories."""

    def __init__(self) -> None:
        """Create an empty container."""
        self._instances: dict[type[Any], Any] = {}
        self._factories: dict[type[Any], tuple[Callable[[ServiceContainer], Any], bool]] = {}

    def register_instance(self, interface: type[T], instance: T) -> None:
        """Register an already-built object for ``interface``."""
        self._ensure_unregistered(interface)
        self._instances[interface] = instance

    def register_factory(
        self,
        interface: type[T],
        factory: Callable[[ServiceContainer], T],
        *,
        singleton: bool = True,
    ) -> None:
        """Register a factory for ``interface``.

        Args:
            interface: The type (usually a Protocol or base class) to resolve by.
            factory: Callable receiving the container, returning the instance.
            singleton: If True (default), the first resolved instance is cached.
        """
        self._ensure_unregistered(interface)
        self._factories[interface] = (factory, singleton)

    def resolve(self, interface: type[T]) -> T:
        """Return the instance registered for ``interface``.

        Raises:
            ServiceError: If nothing is registered for ``interface``.
        """
        if interface in self._instances:
            return cast(T, self._instances[interface])
        if interface in self._factories:
            factory, singleton = self._factories[interface]
            instance = factory(self)
            if singleton:
                self._instances[interface] = instance
                del self._factories[interface]
            return cast(T, instance)
        raise ServiceError(f"No registration for {interface.__qualname__}")

    def is_registered(self, interface: type[Any]) -> bool:
        """Return True if ``interface`` has a registration."""
        return interface in self._instances or interface in self._factories

    def registered_types(self) -> list[str]:
        """Return the names of all registered interfaces (for diagnostics)."""
        names = [t.__qualname__ for t in self._instances] + [
            t.__qualname__ for t in self._factories
        ]
        return sorted(names)

    def _ensure_unregistered(self, interface: type[Any]) -> None:
        if self.is_registered(interface):
            raise ServiceError(f"{interface.__qualname__} is already registered")
