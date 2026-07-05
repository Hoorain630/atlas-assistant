"""End-to-end tests of the execution pipeline through the gateway."""

import asyncio

from atlas.events.bus import EventBus
from atlas.execution.actions import Action
from atlas.execution.context import ActionContext, TrustLevel
from atlas.execution.results import ActionResult, ActionStatus
from tests.unit.conftest import ECHO_SAFE, GatewayHarness


async def test_safe_action_full_happy_path(
    approving_harness: GatewayHarness, topics: list[str]
) -> None:
    action = Action(type="test.echo", parameters={"hello": "world"})
    result = await approving_harness.gateway.submit(action, ActionContext())

    assert result.status is ActionStatus.SUCCEEDED
    assert result.validated is True
    assert result.output == {"echo": {"hello": "world"}}
    assert result.started_at is not None and result.finished_at is not None
    assert topics == [
        "execution.instruction.created",
        "execution.validation.passed",
        "execution.permission.granted",
        "execution.started",
        "execution.completed",
    ]
    # SAFE actions are not written to the audit chain (lightweight logging only).
    assert await approving_harness.audit.records() == []


async def test_moderate_action_confirmed_executes_and_audits(
    approving_harness: GatewayHarness, topics: list[str]
) -> None:
    action = Action(type="filesystem.copy", parameters={"source": "a", "destination": "b"})
    result = await approving_harness.gateway.submit(action, ActionContext())

    assert result.status is ActionStatus.SUCCEEDED
    assert topics == [
        "execution.instruction.created",
        "execution.validation.passed",
        "execution.confirmation.requested",
        "execution.permission.granted",
        "execution.started",
        "execution.audit.logged",
        "execution.completed",
    ]
    records = await approving_harness.audit.records()
    assert len(records) == 1
    assert records[0].action_type == "filesystem.copy"
    assert await approving_harness.audit.verify_chain() is True


async def test_confirmation_refused_denies_and_audits(
    denying_harness: GatewayHarness, topics: list[str]
) -> None:
    action = Action(type="filesystem.delete", parameters={"path": "C:/x"})
    result = await denying_harness.gateway.submit(action, ActionContext())

    assert result.status is ActionStatus.DENIED
    assert result.error is not None and "confirmation" in result.error
    assert "execution.permission.denied" in topics
    assert "execution.started" not in topics
    assert denying_harness.echo.calls == []  # nothing executed
    records = await denying_harness.audit.records()
    assert len(records) == 1 and records[0].status is ActionStatus.DENIED


async def test_unknown_capability_fails_validation(
    approving_harness: GatewayHarness, topics: list[str]
) -> None:
    result = await approving_harness.gateway.submit(
        Action(type="ghost.capability"), ActionContext()
    )
    assert result.status is ActionStatus.FAILED
    assert result.error is not None and "validation failed" in result.error
    assert "execution.validation.failed" in topics
    assert "execution.started" not in topics


async def test_parameter_schema_violations_fail_validation(
    approving_harness: GatewayHarness,
) -> None:
    missing = await approving_harness.gateway.submit(
        Action(type="filesystem.delete"), ActionContext()
    )
    assert missing.status is ActionStatus.FAILED and "path" in (missing.error or "")

    wrong_type = await approving_harness.gateway.submit(
        Action(type="filesystem.delete", parameters={"path": 123}), ActionContext()
    )
    assert wrong_type.status is ActionStatus.FAILED

    extra = await approving_harness.gateway.submit(
        Action(type="filesystem.delete", parameters={"path": "x", "force": True}),
        ActionContext(),
    )
    assert extra.status is ActionStatus.FAILED and "force" in (extra.error or "")


async def test_untrusted_context_denies_dangerous_action(
    approving_harness: GatewayHarness,
) -> None:
    action = Action(type="filesystem.delete", parameters={"path": "C:/x"})
    result = await approving_harness.gateway.submit(
        action, ActionContext(trust=TrustLevel.UNTRUSTED)
    )
    assert result.status is ActionStatus.DENIED  # even though confirmations approve
    assert approving_harness.echo.calls == []


async def test_executor_exception_becomes_failed_result(
    approving_harness: GatewayHarness, topics: list[str]
) -> None:
    class ExplodingExecutor:
        async def execute(self, action: Action, context: ActionContext) -> ActionResult:
            raise RuntimeError("device unplugged")

    approving_harness.registry.unbind("test.echo")
    approving_harness.registry.bind(ECHO_SAFE, ExplodingExecutor(), provider_id="broken")
    result = await approving_harness.gateway.submit(Action(type="test.echo"), ActionContext())
    assert result.status is ActionStatus.FAILED
    assert "device unplugged" in (result.error or "")
    assert "execution.failed" in topics


async def test_slow_executor_times_out(approving_harness: GatewayHarness) -> None:
    class SlowExecutor:
        async def execute(self, action: Action, context: ActionContext) -> ActionResult:
            await asyncio.sleep(10)
            raise AssertionError("unreachable")

    approving_harness.registry.unbind("test.echo")
    approving_harness.registry.bind(ECHO_SAFE, SlowExecutor(), provider_id="slow")
    result = await approving_harness.gateway.submit(Action(type="test.echo"), ActionContext())
    assert result.status is ActionStatus.TIMED_OUT


async def test_mismatched_result_rejected_by_result_validation(
    approving_harness: GatewayHarness,
) -> None:
    class ConfusedExecutor:
        async def execute(self, action: Action, context: ActionContext) -> ActionResult:
            return ActionResult(action_id="someone-elses-action", status=ActionStatus.SUCCEEDED)

    approving_harness.registry.unbind("test.echo")
    approving_harness.registry.bind(ECHO_SAFE, ConfusedExecutor(), provider_id="confused")
    result = await approving_harness.gateway.submit(Action(type="test.echo"), ActionContext())
    assert result.status is ActionStatus.FAILED
    assert "different action" in (result.error or "")
    assert result.validated is False


async def test_protocol_bind_and_unbind(tmp_path: object, bus: EventBus) -> None:
    from tests.unit.conftest import EchoExecutor

    harness = GatewayHarness(tmp_path, bus, approve=True)  # type: ignore[arg-type]
    await harness.audit.start()
    harness.gateway.unbind("test.echo")
    assert harness.registry.resolve("test.echo") is None
    harness.gateway.bind(ECHO_SAFE, EchoExecutor())
    assert harness.registry.resolve("test.echo") is not None
    await harness.audit.stop()
