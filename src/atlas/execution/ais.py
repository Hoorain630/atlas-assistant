"""Atlas Instruction Set (AIS) — the internal instruction language.

AIS is how intelligence talks to execution. Every AI model, agent, workflow
step, and UI command expresses "do something" as an immutable, versioned,
validated **Instruction** — never as a Python call. The runtime is the only
thing that turns instructions into effects, and only through the full
pipeline (verify -> policy -> permission -> confirm -> execute -> audit).

AIS *is* the Action DSL: :class:`~atlas.execution.actions.Action` is the
instruction model (parameters, metadata, correlation id, timestamp, priority,
permission expectations, ``ais_version``). This module gives the language its
name, its versioning entry point, and the one sanctioned way to parse
untrusted producer output into a validated instruction.

Provider independence: instructions name a *capability* (``filesystem.delete``,
``browser.open_url``) — never a provider. Which provider fulfils a capability
is the capability registry's decision alone (SDS §11.3, charter E4).
"""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any

from pydantic import ValidationError

from atlas.core.errors import ExecutionError
from atlas.execution.actions import AIS_VERSION, Action
from atlas.execution.context import ActionContext
from atlas.execution.results import ActionResult

__all__ = [
    "AIS_VERSION",
    "Instruction",
    "InstructionContext",
    "InstructionResult",
    "parse_instruction",
]

Instruction = Action
"""The AIS instruction model (alias of the Action DSL model)."""

InstructionContext = ActionContext
"""Execution context an instruction runs within."""

InstructionResult = ActionResult
"""Outcome of one instruction's trip through the runtime."""


def parse_instruction(payload: Mapping[str, Any]) -> Instruction:
    """Validate untrusted producer output (AI tool call, API body) into an Instruction.

    This is the single sanctioned entry point for turning raw data into an
    instruction. Unknown fields, malformed types, bad type names, and
    unsupported future ``ais_version`` values are rejected — validation
    failures are errors, never behavior.

    Raises:
        ExecutionError: If the payload is not a valid AIS instruction.
    """
    try:
        instruction = Instruction.model_validate(payload)
    except ValidationError as exc:
        raise ExecutionError(f"Invalid AIS instruction: {exc}") from exc
    if instruction.ais_version > AIS_VERSION:
        raise ExecutionError(
            f"Instruction declares AIS v{instruction.ais_version}, but this runtime "
            f"supports up to v{AIS_VERSION}"
        )
    return instruction
