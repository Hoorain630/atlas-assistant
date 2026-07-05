"""Aggregated health reporting across all registered services."""

from __future__ import annotations

from atlas.interfaces.service import Service
from atlas.models.health import HealthState, HealthStatus


class HealthService:
    """Tracks every started service and aggregates their health.

    Later phases expose this over the local API for the tray icon and the
    diagnostics dashboard; the foundation uses it for startup checks.
    """

    def __init__(self) -> None:
        """Create an empty registry."""
        self._services: list[Service] = []

    def track(self, service: Service) -> None:
        """Add ``service`` to health tracking."""
        self._services.append(service)

    def report(self) -> dict[str, HealthStatus]:
        """Return the current health of every tracked service."""
        return {service.name: service.health() for service in self._services}

    def overall(self) -> HealthStatus:
        """Aggregate: the worst individual state wins."""
        report = self.report()
        if not report:
            return HealthStatus.degraded("no services tracked")
        failing = [name for name, status in report.items() if status.state is HealthState.FAILING]
        if failing:
            return HealthStatus.failing(f"failing: {', '.join(sorted(failing))}")
        degraded = [name for name, status in report.items() if status.state is HealthState.DEGRADED]
        if degraded:
            return HealthStatus.degraded(f"degraded: {', '.join(sorted(degraded))}")
        return HealthStatus.ok(f"{len(report)} service(s) healthy")
