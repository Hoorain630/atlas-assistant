"""Shared fixtures and fakes for the runtime test suite."""

from pathlib import Path

import pytest

from atlas.events.bus import EventBus
from atlas.events.envelope import Event
from atlas.execution.actions import Action
from atlas.execution.context import ActionContext
from atlas.execution.permissions import PermissionClass
from atlas.execution.registry import CapabilityDescriptor
from atlas.execution.results import ActionResult, ActionStatus
from atlas.runtime.audit import SqliteAuditLog
from atlas.runtime.capabilities import AtlasCapabilityRegistry
from atlas.runtime.confirmation import ConfirmationEngine, StaticConfirmationProvider
from atlas.runtime.gateway import AtlasExecutionGateway
from atlas.runtime.permissions import AtlasPermissionManager
from atlas.runtime.policies import AtlasPolicyEngine
from atlas.runtime.verifier import AtlasActionVerifier


class EchoExecutor:
    """Test executor that records calls and echoes parameters back."""

    def __init__(self) -> None:
        self.calls: list[Action] = []

    async def execute(self, action: Action, context: ActionContext) -> ActionResult:
        self.calls.append(action)
        return ActionResult(
            action_id=action.action_id,
            status=ActionStatus.SUCCEEDED,
            output={"echo": dict(action.parameters)},
        )


ECHO_SAFE = CapabilityDescriptor(
    name="test.echo",
    description="Echo parameters back (SAFE).",
    permission_class=PermissionClass.SAFE,
)
COPY_MODERATE = CapabilityDescriptor(
    name="filesystem.copy",
    description="Copy a file (MODERATE).",
    permission_class=PermissionClass.MODERATE,
    parameters_schema={
        "type": "object",
        "properties": {"source": {"type": "string"}, "destination": {"type": "string"}},
        "required": ["source", "destination"],
        "additionalProperties": False,
    },
)
DELETE_DANGEROUS = CapabilityDescriptor(
    name="filesystem.delete",
    description="Delete a file (DANGEROUS).",
    permission_class=PermissionClass.DANGEROUS,
    parameters_schema={
        "type": "object",
        "properties": {"path": {"type": "string"}},
        "required": ["path"],
        "additionalProperties": False,
    },
    undoable=True,
)


@pytest.fixture()
async def bus() -> EventBus:
    started = EventBus()
    await started.start()
    return started


@pytest.fixture()
def topics(bus: EventBus) -> list[str]:
    """Collect every published topic, in order."""
    seen: list[str] = []

    async def collect(event: Event) -> None:
        seen.append(event.topic)

    bus.subscribe("*", collect)
    return seen


class GatewayHarness:
    """A fully wired gateway with swappable confirmation answer."""

    def __init__(self, tmp_path: Path, bus: EventBus, *, approve: bool) -> None:
        self.registry = AtlasCapabilityRegistry()
        self.audit = SqliteAuditLog(tmp_path / "audit.db")
        self.policies = AtlasPolicyEngine()
        self.permissions = AtlasPermissionManager(self.registry, self.policies)
        self.verifier = AtlasActionVerifier(self.registry)
        self.confirmation = ConfirmationEngine(
            StaticConfirmationProvider(approved=approve), bus, timeout_seconds=1.0
        )
        self.gateway = AtlasExecutionGateway(
            registry=self.registry,
            verifier=self.verifier,
            permissions=self.permissions,
            confirmation=self.confirmation,
            audit=self.audit,
            bus=bus,
            execution_timeout_seconds=0.5,
        )
        self.echo = EchoExecutor()
        self.registry.bind(ECHO_SAFE, self.echo, provider_id="test")
        self.registry.bind(COPY_MODERATE, self.echo, provider_id="test")
        self.registry.bind(DELETE_DANGEROUS, self.echo, provider_id="test")


@pytest.fixture()
async def approving_harness(tmp_path: Path, bus: EventBus) -> GatewayHarness:
    harness = GatewayHarness(tmp_path, bus, approve=True)
    await harness.audit.start()
    return harness


@pytest.fixture()
async def denying_harness(tmp_path: Path, bus: EventBus) -> GatewayHarness:
    harness = GatewayHarness(tmp_path, bus, approve=False)
    await harness.audit.start()
    return harness
