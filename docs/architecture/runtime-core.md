# Runtime & Execution Core

The runtime (`atlas/runtime/`) is the **implemented** execution platform behind the
contracts in `atlas/execution/`. Every future feature — voice, AI, memory, automation,
vision, browser, Windows integration — produces AIS instructions and consumes results;
none of them ever reaches an executor directly.

## Mandatory flow

```
User → Voice/Text → AI → Planner → AIS instruction
     → Runtime (validation → policy → permission → confirmation)
     → Execution Gateway → Capability Registry → Plugin/Provider → OS
     → result validation → Audit Log → events → Response
```

## Components (all implemented and tested)

| Component | Module | What it does |
|---|---|---|
| Runtime Manager | `runtime/manager.py` | Facade + composition root of the core: builds and owns every component below; `submit()` is the one entry point; a lifecycle `Service` started by the application |
| Capability Registry | `runtime/capabilities.py` | Multi-provider registry: `bind`/`unbind`, versioning, priority, enable/disable, resolution. **Producers never see provider identities** — resolution is the runtime's decision |
| Verifier | `runtime/verifier.py` | Deterministic pre-flight: capability exists & enabled, parameters validate against the declared JSON-Schema (subset: type/required/additionalProperties/enum) |
| Policy Engine | `runtime/policies.py` | Declarative rules from `config/policies/rules.yaml` (+ built-in untrusted-provenance rule); can only escalate, force confirmation, or deny — never relax |
| Permission Manager | `runtime/permissions.py` | Fail-closed verdicts: unknown capability → DENY; SAFE → ALLOW; everything else → CONFIRM; producer hints can only tighten |
| Confirmation Engine | `runtime/confirmation.py` | Interface-independent consent: providers render the question (CLI shipped; voice/GUI/mobile later); responses are **hash-bound** to the exact instruction (TOCTOU defense); timeout/mismatch/error = NO |
| Execution Gateway | `runtime/gateway.py` | Runs the nine-stage pipeline; time-bounds executors; validates results; audits; publishes events. The only holder of executor references |
| Audit Logger | `runtime/audit.py` | Append-only SQLite store (`data/audit.db`), SHA-256 hash chain (tamper-evident, `verify_chain()`), mirrors to `logs/security.log`. Records everything above SAFE |
| Background Task Manager | `runtime/background.py` | Named, supervised, cancellable async tasks; failures become `system.error` events |
| Service Registry / Lifecycle | `core/container.py` / `core/application.py` | Pre-existing foundation services the runtime plugs into (unchanged) |

## Atlas Instruction Set (AIS)

AIS (`atlas/execution/ais.py`) is the Action DSL under its runtime name: immutable,
versioned (`ais_version`), validated instructions. `parse_instruction(payload)` is the
single sanctioned way to turn AI/tool-call output into an instruction — malformed
payloads, unknown fields, and future versions are rejected as errors, never behavior.
Machine contract: [`action-schema.json`](action-schema.json) (generated from the model).

## Permission levels

Runtime names map onto the charter's classes (both spellings are the same enum member):

| Runtime name | Charter class | Gate |
|---|---|---|
| `SAFE` | SAFE | Execute silently; security-stream log only |
| `CONFIRMATION_REQUIRED` | MODERATE | Confirmation (standing grants later) |
| `HIGH_RISK` | DANGEROUS | Explicit confirmation naming exact targets |
| `CRITICAL` | *(new, strictest)* | Declaration-only — policy escalation **cannot create it** (ladder caps at DANGEROUS); no standing grants, ever |

## Event topics published by the runtime

`execution.instruction.created` · `execution.validation.passed|failed` ·
`execution.confirmation.requested` · `execution.permission.granted|denied` ·
`execution.started` · `execution.completed` · `execution.failed` ·
`execution.audit.logged` — all carrying the instruction's `correlation_id`.

## How a plugin will expose a capability (next milestone)

1. Declare a `CapabilityDescriptor` (`filesystem.delete`, parameters schema, permission class).
2. Implement `ActionExecutor.execute(action, context) -> ActionResult`.
3. `runtime.capabilities.bind(descriptor, executor, provider_id=..., version=...)`.

That's the entire integration surface — no plugin ever sees the permission layer,
the audit store, or another provider.
