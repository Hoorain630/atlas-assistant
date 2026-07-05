"""Tests for deep_merge and health aggregation."""

from atlas.core.health import HealthService
from atlas.models.health import HealthState, HealthStatus
from atlas.utils.merge import deep_merge


def test_deep_merge_nested_and_replacement() -> None:
    base = {"a": {"x": 1, "y": 2}, "keep": True, "list": [1, 2]}
    override = {"a": {"y": 99, "z": 3}, "list": [9]}
    merged = deep_merge(base, override)
    assert merged == {"a": {"x": 1, "y": 99, "z": 3}, "keep": True, "list": [9]}
    assert base["a"] == {"x": 1, "y": 2}  # inputs not mutated


class _FakeService:
    def __init__(self, name: str, status: HealthStatus) -> None:
        self._name = name
        self._status = status

    @property
    def name(self) -> str:
        return self._name

    async def start(self) -> None:  # pragma: no cover - contract stub
        pass

    async def stop(self) -> None:  # pragma: no cover - contract stub
        pass

    def health(self) -> HealthStatus:
        return self._status


def test_health_aggregation_worst_state_wins() -> None:
    service = HealthService()
    assert service.overall().state is HealthState.DEGRADED  # nothing tracked yet

    service.track(_FakeService("a", HealthStatus.ok("fine")))
    assert service.overall().state is HealthState.OK

    service.track(_FakeService("b", HealthStatus.degraded("meh")))
    assert service.overall().state is HealthState.DEGRADED

    service.track(_FakeService("c", HealthStatus.failing("dead")))
    overall = service.overall()
    assert overall.state is HealthState.FAILING
    assert "c" in overall.detail
    assert set(service.report()) == {"a", "b", "c"}
