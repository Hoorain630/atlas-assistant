"""Reasoning agent: decompose a compound request and orchestrate specialists.

It plans an ordered list of steps, dispatches each to the right specialist
*over the bus* (never calling them directly), collects the results, and
synthesizes a single answer. It is itself a specialist the coordinator can
route to, so multi-step handling composes cleanly.
"""

from __future__ import annotations

import asyncio
import json
import re
from dataclasses import dataclass
from typing import Any, Protocol

from loguru import logger

from assistant.agents.base import Awaiter, SpecialistAgent, new_id
from assistant.agents.events import TaskCompleted, TaskDispatched
from assistant.core.bus import EventBus
from assistant.llm.errors import ProviderError
from assistant.llm.router import ModelRouter
from assistant.llm.types import ChatMessage

# Agents a plan step may target (reasoning cannot recurse into itself).
_STEP_AGENTS = ("execution", "research", "vision", "memory")
_MAX_STEPS = 5


@dataclass(frozen=True)
class PlanStep:
    agent: str
    instruction: str


class Planner(Protocol):
    async def plan(self, instruction: str) -> list[PlanStep]: ...
    async def synthesize(
        self, instruction: str, steps: list[PlanStep], results: list[str]
    ) -> str: ...


class LLMPlanner:
    """Plans and synthesizes multi-step requests with the LLM."""

    def __init__(self, router: ModelRouter, *, provider: str | None = None) -> None:
        self._router = router
        self._provider = provider

    async def plan(self, instruction: str) -> list[PlanStep]:
        system = (
            "Break the user's request into an ordered list of at most "
            f"{_MAX_STEPS} steps. Each step names one agent from "
            f"{list(_STEP_AGENTS)} and a concrete instruction for it. "
            'Reply with ONLY JSON: {"steps": [{"agent": "...", "instruction": "..."}]}.'
        )
        try:
            result = await self._router.generate(
                [ChatMessage.system(system), ChatMessage.user(instruction)],
                provider=self._provider,
                max_tokens=400,
            )
        except ProviderError:
            logger.opt(exception=True).warning("Planner LLM failed; single execution step")
            return [PlanStep("execution", instruction)]
        return _parse_steps(result.message.content, instruction)

    async def synthesize(
        self, instruction: str, steps: list[PlanStep], results: list[str]
    ) -> str:
        transcript = "\n".join(
            f"Step {i + 1} ({step.agent}): {step.instruction}\n-> {result}"
            for i, (step, result) in enumerate(zip(steps, results, strict=False))
        )
        system = (
            "You ran a multi-step plan for the user. Given the step results, write one "
            "concise, natural reply that answers the original request. Don't mention the "
            "steps unless it helps."
        )
        try:
            result = await self._router.generate(
                [
                    ChatMessage.system(system),
                    ChatMessage.user(f"Original request: {instruction}\n\n{transcript}"),
                ],
                provider=self._provider,
                max_tokens=512,
            )
        except ProviderError:
            return transcript  # fall back to the raw step results
        return result.message.content


def _parse_steps(content: str, instruction: str) -> list[PlanStep]:
    match = re.search(r"\{.*\}", content, re.DOTALL)
    if match is not None:
        try:
            raw = json.loads(match.group()).get("steps", [])
            steps = [
                PlanStep(str(item["agent"]).strip().lower(), str(item["instruction"]).strip())
                for item in raw
                if str(item.get("agent", "")).strip().lower() in _STEP_AGENTS
                and str(item.get("instruction", "")).strip()
            ]
            if steps:
                return steps[:_MAX_STEPS]
        except (json.JSONDecodeError, ValueError, AttributeError, TypeError, KeyError):
            pass
    logger.warning("Unparseable plan; falling back to a single execution step")
    return [PlanStep("execution", instruction)]


class ReasoningAgent(SpecialistAgent):
    name = "reasoning"

    def __init__(
        self, bus: EventBus, planner: Planner, *, step_timeout: float = 60.0
    ) -> None:
        super().__init__(bus)
        self._planner = planner
        self._timeout = step_timeout
        self._awaiter = Awaiter()

    def _subscribe(self) -> None:
        super()._subscribe()  # TaskDispatched addressed to "reasoning"
        self._on(TaskCompleted, self._on_sub_completed)  # collect its sub-tasks

    def stop(self) -> None:
        self._awaiter.cancel_all()
        super().stop()

    async def handle(self, instruction: str, context: dict[str, Any], turn_id: str) -> str:
        steps = await self._planner.plan(instruction)
        results: list[str] = []
        for step in steps:
            sub_id = new_id()
            future = self._awaiter.expect(sub_id)
            await self.bus.publish(
                TaskDispatched(
                    turn_id=turn_id,
                    task_id=sub_id,
                    agent=step.agent,
                    instruction=step.instruction,
                    context={"prior_results": list(results)},
                )
            )
            try:
                completed: TaskCompleted = await asyncio.wait_for(future, self._timeout)
                results.append(completed.output)
            except TimeoutError:
                self._awaiter.resolve(sub_id, None)
                results.append(f"[{step.agent}] timed out")
        return await self._planner.synthesize(instruction, steps, results)

    async def _on_sub_completed(self, event: TaskCompleted) -> None:
        self._awaiter.resolve(event.task_id, event)
