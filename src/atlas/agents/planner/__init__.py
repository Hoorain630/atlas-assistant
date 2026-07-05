"""Planner/Orchestrator agent (later phase).

Decomposes intents into Action DAGs, owns the task tree, delegates to
specialists. Holds NO capabilities - it can plan, never execute.

TODO(later phase): AgentSpec + prompt pack; runs on the shared agent runtime.
"""
