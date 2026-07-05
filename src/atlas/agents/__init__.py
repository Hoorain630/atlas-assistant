"""Agents layer: specialized cooperating agents, coordinated — not conversing.

Atlas is a small society of agents (SDS §8): an orchestrating planner
delegates typed tasks to specialists, each with a narrow capability scope
(least privilege at the AI level). Agents are **declarative** — an
:class:`~atlas.agents.base.AgentSpec` (role prompts under ``atlas/prompts/``,
allowed capabilities, model policy) plus a shared runtime; adding an agent
means writing a spec, not a module.

Coordination rules (enforced by the future runtime):
    * delegation via typed AgentTask/AgentResult — no free-form agent chat
    * shared state only through the task-tree blackboard (observable, auditable)
    * agents cannot expand their own scope; escalation returns to the planner
    * every agent-produced Action still passes the Execution Gateway — no bypass
"""

from atlas.agents.base import Agent, AgentResult, AgentSpec, AgentTask, AgentTaskStatus

__all__ = ["Agent", "AgentResult", "AgentSpec", "AgentTask", "AgentTaskStatus"]
