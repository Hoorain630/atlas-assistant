"""Confirmation engine: interface-independent, hash-bound user consent.

The engine is decoupled from *how* the user is asked: a
:class:`ConfirmationProvider` renders the question over any surface (CLI
today; voice, GUI, mobile later) and returns a response. Two hard rules:

* **Hash binding (TOCTOU defense):** every request carries a hash over the
  instruction's exact type + parameters + id; a response only counts if it
  echoes that hash. Nothing can mutate between consent and execution.
* **Fail closed:** timeout, provider error, or hash mismatch all mean NO.
"""

from __future__ import annotations

import asyncio
import hashlib
import json
from typing import Protocol, runtime_checkable
from uuid import uuid4

from pydantic import BaseModel, ConfigDict, Field

from atlas.core.logging import get_logger
from atlas.events.bus import EventBus
from atlas.events.envelope import Event, EventPriority
from atlas.execution.actions import Action
from atlas.execution.permissions import PermissionClass


def action_binding_hash(action: Action) -> str:
    """Hash binding a confirmation to this exact instruction's contents."""
    canonical = json.dumps(
        {"type": action.type, "action_id": action.action_id, "parameters": dict(action.parameters)},
        sort_keys=True,
        default=str,
    )
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


class ConfirmationRequest(BaseModel):
    """One question put to the user, on whatever surface is active."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    request_id: str = Field(default_factory=lambda: uuid4().hex)
    action_id: str
    action_type: str
    classification: PermissionClass
    summary: str = Field(description="Human-readable statement of the exact effect.")
    binding_hash: str
    timeout_seconds: float = 60.0


class ConfirmationResponse(BaseModel):
    """The user's answer, bound to the request it answers."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    request_id: str
    approved: bool
    binding_hash: str
    responder: str = "unknown"


@runtime_checkable
class ConfirmationProvider(Protocol):
    """Surface adapter that presents a request and collects an answer."""

    async def request(self, request: ConfirmationRequest) -> ConfirmationResponse:
        """Ask the user; implementations must echo ``request.binding_hash``."""
        ...


class StaticConfirmationProvider:
    """Fixed-answer provider: the headless default (deny) and a test double."""

    def __init__(self, *, approved: bool, responder: str = "static") -> None:
        """Configure the fixed answer."""
        self._approved = approved
        self._responder = responder

    async def request(self, request: ConfirmationRequest) -> ConfirmationResponse:
        """Answer immediately with the configured verdict."""
        return ConfirmationResponse(
            request_id=request.request_id,
            approved=self._approved,
            binding_hash=request.binding_hash,
            responder=self._responder,
        )


class CliConfirmationProvider:
    """Console confirmation for development and testing.

    Prints the exact effect and reads y/N from stdin (in a worker thread so
    the event loop never blocks). Anything but an explicit yes is a no.
    """

    async def request(self, request: ConfirmationRequest) -> ConfirmationResponse:
        """Prompt on the console; default answer is deny."""
        prompt = (
            f"\n[Atlas confirmation] {request.classification.value.upper()}: "
            f"{request.summary}\nApprove? [y/N]: "
        )
        answer = await asyncio.to_thread(input, prompt)
        return ConfirmationResponse(
            request_id=request.request_id,
            approved=answer.strip().lower() in ("y", "yes"),
            binding_hash=request.binding_hash,
            responder="cli",
        )


class ConfirmationEngine:
    """Requests, times out, and verifies confirmations; publishes events."""

    def __init__(
        self,
        provider: ConfirmationProvider,
        bus: EventBus,
        *,
        timeout_seconds: float = 60.0,
    ) -> None:
        """Wire the engine to its surface provider and the event bus."""
        self._provider = provider
        self._bus = bus
        self._timeout = timeout_seconds
        self._logger = get_logger("runtime.confirmation")

    async def confirm(self, action: Action, classification: PermissionClass, summary: str) -> bool:
        """Ask the user to approve ``action``; False on timeout/mismatch/error."""
        binding_hash = action_binding_hash(action)
        request = ConfirmationRequest(
            action_id=action.action_id,
            action_type=action.type,
            classification=classification,
            summary=summary,
            binding_hash=binding_hash,
            timeout_seconds=self._timeout,
        )
        await self._bus.publish(
            Event(
                topic="execution.confirmation.requested",
                source="runtime.confirmation",
                priority=EventPriority.HIGH,
                correlation_id=action.correlation_id,
                payload={
                    "request_id": request.request_id,
                    "action_id": action.action_id,
                    "action_type": action.type,
                    "classification": classification.value,
                    "summary": summary,
                },
            )
        )
        try:
            response = await asyncio.wait_for(
                self._provider.request(request), timeout=self._timeout
            )
        except TimeoutError:
            self._logger.warning("Confirmation timed out for %s; denying", action.type)
            return False
        except Exception:
            self._logger.exception("Confirmation provider failed for %s; denying", action.type)
            return False
        if response.binding_hash != binding_hash:
            self._logger.warning(
                "Confirmation hash mismatch for %s (TOCTOU guard); denying", action.type
            )
            return False
        return response.approved
