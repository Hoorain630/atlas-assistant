# Atlas Prompt Packs

Prompts are **versioned data, never Python string literals** (charter: data over code).
Each category directory is a *prompt pack* consumed by one agent role; the future prompt
manager loads, renders, and logs them (template hash + variables) so any historical
behavior is reproducible.

## File format

Markdown with YAML frontmatter:

```markdown
---
id: planner.system
version: 1
description: System prompt for the planner agent
variables: [user_profile, capability_list]
---
You are the Atlas planner...
Available capabilities:
{capability_list}
```

Rules:

- `{variable}` placeholders only; rendering is pure substitution (no logic in templates).
- Provider-specific dialect overrides live in a `_dialects/<provider>/` subfolder using
  the same `id`, applied on top of the base prompt.
- Prompt changes ship through the eval gate like code (charter: evaluate against real
  examples before shipping).

## Categories

| Directory | Consumed by |
|---|---|
| `conversation/` | Conversation agent: persona, dialogue, clarification |
| `planner/` | Planner/orchestrator: decomposition into Action DAGs |
| `reasoning/` | Reasoning agent: analysis, ambiguity resolution |
| `memory/` | Memory agent: salience, extraction, summarization |
| `coding/` | Coding agent (later): code generation and explanation |
| `system/` | Cross-cutting: safety preambles, untrusted-content framing |

No prompts ship yet — packs land with their agents.
