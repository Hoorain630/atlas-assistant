# Atlas Workflow Definitions

Workflows are **declarative YAML documents** — data, not code — validated against a
schema and executed step-by-step by the future workflow engine. Editing a workflow is
a config change: diffable, reviewable, versionable.

## Planned document format

```yaml
# study-mode.yaml (illustrative; schema finalizes with the workflow engine)
name: study-mode
version: 1
description: Set up my study environment
triggers:
  - type: voice          # voice | schedule | event | manual
    phrase: "study mode"
steps:
  - action: close_application     # every step is an Action DSL invocation
    parameters: { name: "discord" }
  - action: open_application
    parameters: { name: "obsidian" }
  - action: spotify.play
    parameters: { playlist: "focus" }
    on_failure: continue          # continue | abort | compensate
approval: none                    # none | attended | per-run
```

## Rules

- Every step is an **Action** (see `docs/architecture/action-dsl.md`) and passes the
  Execution Gateway individually — workflows get no permission shortcuts.
- A workflow's maximum permission class is computed at save time and displayed;
  DANGEROUS steps force attended runs with an approval gate.
- Instances are durable and resumable; compensating steps declare rollback.

Example files that will live here: `study-mode.yaml`, `coding-mode.yaml`,
`gaming-mode.yaml`. None ship until the workflow engine lands.
