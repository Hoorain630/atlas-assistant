"""Tests for the dependency-injection container."""

import pytest

from atlas.core.container import ServiceContainer
from atlas.core.errors import ServiceError


class Greeter:
    def __init__(self, greeting: str = "hello") -> None:
        self.greeting = greeting


def test_register_and_resolve_instance() -> None:
    container = ServiceContainer()
    instance = Greeter()
    container.register_instance(Greeter, instance)
    assert container.resolve(Greeter) is instance


def test_factory_singleton_caches_instance() -> None:
    container = ServiceContainer()
    container.register_factory(Greeter, lambda c: Greeter("hi"))
    first = container.resolve(Greeter)
    assert container.resolve(Greeter) is first


def test_factory_transient_builds_fresh_instances() -> None:
    container = ServiceContainer()
    container.register_factory(Greeter, lambda c: Greeter(), singleton=False)
    assert container.resolve(Greeter) is not container.resolve(Greeter)


def test_factory_receives_container_for_nested_resolution() -> None:
    class Consumer:
        def __init__(self, greeter: Greeter) -> None:
            self.greeter = greeter

    container = ServiceContainer()
    container.register_instance(Greeter, Greeter("yo"))
    container.register_factory(Consumer, lambda c: Consumer(c.resolve(Greeter)))
    assert container.resolve(Consumer).greeter.greeting == "yo"


def test_duplicate_registration_rejected() -> None:
    container = ServiceContainer()
    container.register_instance(Greeter, Greeter())
    with pytest.raises(ServiceError, match="already registered"):
        container.register_factory(Greeter, lambda c: Greeter())


def test_unregistered_type_raises() -> None:
    with pytest.raises(ServiceError, match="No registration"):
        ServiceContainer().resolve(Greeter)


def test_diagnostics_listing() -> None:
    container = ServiceContainer()
    container.register_instance(Greeter, Greeter())
    assert container.is_registered(Greeter)
    assert "Greeter" in container.registered_types()[0]
