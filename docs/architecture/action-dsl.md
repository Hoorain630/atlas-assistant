# The Action DSL

**AI models never execute Python.** Every capability invocation is a structured,
validated, immutable `Action` object — produced by models (via tool calling or
structured output), by workflows (YAML steps), or by UI commands, and consumed only
by the Execution Gateway.

The schema is defined once, in code, as `atlas.execution.actions.Action` (pydantic),
and exported as JSON Schema to [`action-schema.json`](action-schema.json) — that export
is exactly the contract future AI providers receive.

## Fields

| Field | Type | Meaning |
|---|---|---|
| `type` | string, `^[a-z][a-z0-9_]*(\.[a-z][a-z0-9_]*)*$` | Capability to invoke (`delete_file`, `spotify.play`) |
| `parameters` | object | Arguments; validated against the capability's declared JSON Schema at verification time |
| `confirmation_required` | bool \| null | `null` derives from permission class; `true` forces confirmation; `false` **cannot downgrade** — ignored for MODERATE/DANGEROUS |
| `requested_permission` | `safe` \| `moderate` \| `dangerous` \| null | Producer's severity expectation — informational only; the registry + policies are authoritative and may only be stricter |
| `metadata` | object | Producer annotations (agent name, plan step id) |
| `correlation_id` | string | Interaction/task-tree grouping (auto-generated if absent) |
| `action_id` | string | Unique id (auto-generated) |
| `timestamp` | ISO-8601 UTC | Creation time (auto-generated) |
| `priority` | int enum: 0/10/20/30 | LOW / NORMAL / HIGH / CRITICAL |

Unknown fields are **rejected** (`additionalProperties: false`) — a model attempting to
smuggle `python_code` or any unspecified field produces a validation error, not behavior.

## Initial vocabulary (grows via the capability registry)

The DSL is open-vocabulary by design: `type` must resolve to a registered
`CapabilityDescriptor` at verification time. The initial set:

| Action type | Permission class (declared) | Notes |
|---|---|---|
| `open_application` | SAFE | Fuzzy name resolution happens in the capability |
| `launch_browser` | SAFE | Opens URL in managed browser context |
| `read_file` | SAFE | User-profile paths; policy escalates outside them |
| `rename_file` | MODERATE | Undoable (journal entry) |
| `send_email` | MODERATE | Not undoable — confirmation states this |
| `run_workflow` | max class of the workflow's steps | Computed at workflow save time |
| `delete_file` | DANGEROUS | Recycle-bin staged; undo token returned |

## Examples

```json
{ "type": "open_application", "parameters": { "name": "spotify" } }
```

```json
{
  "type": "delete_file",
  "parameters": { "path": "C:/Users/me/old/report.docx" },
  "confirmation_required": true,
  "requested_permission": "dangerous",
  "metadata": { "agent": "automation", "plan_step": "3" },
  "priority": 20
}
```

```json
{ "type": "run_workflow", "parameters": { "name": "study-mode" } }
```

## Lifecycle types

- `ActionContext` (`execution/context.py`) — who/what initiated it, over which surface,
  with which provenance trust (`trusted`/`untrusted`).
- `ActionResult` (`execution/results.py`) — status (`pending → awaiting_confirmation →
  running → succeeded/failed/denied/cancelled/timed_out`), output, `validated` flag,
  undo token.
- `PermissionVerdict`, `VerificationReport`, `AuditRecord` — the paper trail every
  action accumulates on its way through the pipeline.

## Why a DSL instead of code execution

1. **Validation before meaning**: malformed intent fails schema validation, not execution.
2. **Least privilege**: an agent's tool surface is a *filtered list of capability names*,
   not an interpreter.
3. **Auditability**: an Action is serializable evidence — what was asked, by whom, when.
4. **Confirmation binding**: the user confirms a hash of exact contents; nothing can
   mutate between confirmation and execution.
5. **Replaceability**: any AI provider that can emit JSON can drive Atlas; no provider
   is coupled to Python internals.

No parser and no executor exist yet — this phase ships the schema and contracts only.
