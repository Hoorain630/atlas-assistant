"""Tests for the confirmation engine: hash binding, timeouts, providers."""

import asyncio

import pytest

from atlas.events.bus import EventBus
from atlas.execution.actions import Action
from atlas.execution.permissions import PermissionClass
from atlas.runtime.confirmation import (
    CliConfirmationProvider,
    ConfirmationEngine,
    ConfirmationRequest,
    ConfirmationResponse,
    StaticConfirmationProvider,
    action_binding_hash,
)


def _engine(provider: object, bus: EventBus, timeout: float = 0.5) -> ConfirmationEngine:
    return ConfirmationEngine(provider, bus, timeout_seconds=timeout)  # type: ignore[arg-type]


async def test_static_provider_approve_and_deny(bus: EventBus) -> None:
    action = Action(type="filesystem.delete", parameters={"path": "x"})
    approve = _engine(StaticConfirmationProvider(approved=True), bus)
    deny = _engine(StaticConfirmationProvider(approved=False), bus)
    assert await approve.confirm(action, PermissionClass.DANGEROUS, "delete x") is True
    assert await deny.confirm(action, PermissionClass.DANGEROUS, "delete x") is False


async def test_confirmation_publishes_request_event(bus: EventBus, topics: list[str]) -> None:
    action = Action(type="filesystem.copy", parameters={"source": "a", "destination": "b"})
    await _engine(StaticConfirmationProvider(approved=True), bus).confirm(
        action, PermissionClass.MODERATE, "copy a to b"
    )
    assert "execution.confirmation.requested" in topics


async def test_hash_mismatch_is_denied(bus: EventBus) -> None:
    class TamperingProvider:
        async def request(self, request: ConfirmationRequest) -> ConfirmationResponse:
            return ConfirmationResponse(
                request_id=request.request_id,
                approved=True,
                binding_hash="not-the-real-hash",  # approval for something else
            )

    action = Action(type="filesystem.delete", parameters={"path": "x"})
    assert (
        await _engine(TamperingProvider(), bus).confirm(
            action, PermissionClass.DANGEROUS, "delete x"
        )
        is False
    )


async def test_timeout_is_denied(bus: EventBus) -> None:
    class SlowProvider:
        async def request(self, request: ConfirmationRequest) -> ConfirmationResponse:
            await asyncio.sleep(10)
            raise AssertionError("unreachable")

    action = Action(type="filesystem.delete", parameters={"path": "x"})
    assert (
        await _engine(SlowProvider(), bus, timeout=0.05).confirm(
            action, PermissionClass.DANGEROUS, "delete x"
        )
        is False
    )


async def test_provider_exception_is_denied(bus: EventBus) -> None:
    class BrokenProvider:
        async def request(self, request: ConfirmationRequest) -> ConfirmationResponse:
            raise RuntimeError("surface crashed")

    action = Action(type="filesystem.delete", parameters={"path": "x"})
    assert (
        await _engine(BrokenProvider(), bus).confirm(action, PermissionClass.DANGEROUS, "delete x")
        is False
    )


async def test_binding_hash_is_content_sensitive() -> None:
    base = Action(type="filesystem.delete", parameters={"path": "a"})
    same = action_binding_hash(base)
    assert same == action_binding_hash(base)
    different_params = Action(
        type="filesystem.delete",
        parameters={"path": "b"},
        action_id=base.action_id,
        correlation_id=base.correlation_id,
    )
    assert action_binding_hash(different_params) != same


@pytest.mark.parametrize(
    ("answer", "expected"), [("y", True), ("yes", True), ("Y", True), ("n", False), ("", False)]
)
async def test_cli_provider_parses_answers(
    monkeypatch: pytest.MonkeyPatch, answer: str, expected: bool
) -> None:
    monkeypatch.setattr("builtins.input", lambda _prompt: answer)
    request = ConfirmationRequest(
        action_id="a1",
        action_type="filesystem.delete",
        classification=PermissionClass.DANGEROUS,
        summary="delete 1 file",
        binding_hash="h",
    )
    response = await CliConfirmationProvider().request(request)
    assert response.approved is expected
    assert response.binding_hash == "h"
    assert response.responder == "cli"
