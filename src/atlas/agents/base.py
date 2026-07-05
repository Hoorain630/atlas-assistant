"""Agent contracts: declarative specs, typed tasks, typed results."""

from __future__ import annotations

from collections.abc import Mapping
from enum import StrEnum
from typing import Any, Protocol, runtime_checkable
from uuid import uuid4

from pydantic import BaseModel, ConfigDict, Field


class AgentSpec(BaseModel):
    """Declarative definition of one agent (data, not code)."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    name: str = Field(pattern=r"^[a-z][a-z0-9_-]*$", description="e.g. 'planner', 'research'.")
    role_description: str
    prompt_pack: str = Field(description="Prompt directory under atlas/prompts/, e.g. 'planner'.")
    capabilities: tuple[str, ...] = Field(
        default_factory=tuple,
        description="Action types this agent may produce (least privilege); empty = none.",
    )
    model_policy: str = Field(
        default="default",
        description="Routing class for the provider router: 'fast', 'strong', 'local', ...",
    )
    memory_scope: str = Field(
        default="none", description="Memory access: 'none', 'read', 'read-write'."
    )


def _new_id() -> str:
    return uuid4().hex


class AgentTask(BaseModel):
    """One typed delegation from the orchestrator to a specialist agent."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    task_id: str = Field(default_factory=_new_id)
    agent: str = Field(description="Target agent name (AgentSpec.name).")
    objective: str
    input: Mapping[str, Any] = Field(default_factory=dict)
    correlation_id: str = Field(default_factory=_new_id)
    parent_task_id: str | None = Field(
        default=None, description="Task-tree parent (None for the root)."
    )
    budget_tokens: int | None = None
    budget_seconds: float | None = None


class AgentTaskStatus(StrEnum):
    """Terminal outcomes of an agent task."""

    SUCCEEDED = "succeeded"
    FAILED = "failed"
    NEEDS_INPUT = "needs_input"
    """The agent requires information only the user can provide."""
    NEEDS_ESCALATION = "needs_escalation"
    """The task requires capabilities outside the agent's scope; only the
    orchestrator may re-plan, and only the permission layer may approve."""


class AgentResult(BaseModel):
    """Typed result an agent returns to the orchestrator."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    task_id: str
    status: AgentTaskStatus
    output: Mapping[str, Any] = Field(default_factory=dict)
    reason: str = Field(default="", description="Failure/escalation explanation.")


@runtime_checkable
class Agent(Protocol):
    """Contract the shared agent runtime implements per spec.

    TODO(later phase): one generic runtime executes any AgentSpec —
    prompt assembly, provider routing, tool-surface filtering, budgets.
    """

    @property
    def spec(self) -> AgentSpec:
        """The declarative definition this agent runs under."""
        ...

    async def handle(self, task: AgentTask) -> AgentResult:
        """Execute one task within spec scope and budgets."""
        ...
