# Architecture Review — Runtime & Execution Core

**Review type:** Senior architecture review before the next milestone (conversational loop)
**Scope:** `atlas/runtime/`, `atlas/execution/` (incl. AIS), their integration into the
application, event integration, dependency graph, public APIs, documentation.
**Method:** Code re-read with adversarial focus; every finding below was verified in the
source (not inferred from documentation). Quality gates at review time: 138 tests green,
95.9 % coverage, ruff/mypy-strict clean.
**Date:** 2026-07-05

---

## 1. Strengths (verified)

1. **The separation of intelligence and execution is structural, not procedural.**
   Executor references live only inside `AtlasCapabilityRegistry`, reachable only through
   the gateway owned by `AtlasRuntime`. There is no second code path to a side effect,
   and the end-to-end tests exercise the full pipeline rather than mocking it away.
2. **Fail-closed is consistently implemented** — unknown capability, disabled provider,
   policy exception (`test_internal_error_denies`), confirmation timeout, provider crash,
   and hash mismatch all deny. The failure paths are tested as thoroughly as the happy path.
3. **Dependency direction is clean.** `atlas/execution/` (contracts) imports nothing from
   `atlas/runtime/` (implementations); `atlas/runtime/` is imported by exactly one place
   outside itself — the composition root (`core/application.py`). Providers/agents remain
   untouched by the runtime.
4. **The TOCTOU confirmation design is right in principle**: hash binding over exact
   contents, echoed by providers, engine-verified, with a real tampering test.
5. **Audit integrity is real**: hash chain survives reopen, and the tamper test edits the
   database with raw SQL and proves detection.
6. **Backwards compatibility discipline held**: all 72 pre-existing tests pass unmodified;
   permission-level extensions used enum aliases instead of breaking renames; the
   CRITICAL/escalation-cap decision is documented in code and tested.
7. **Event integration gives full pipeline observability** by correlation id, with exact
   event-sequence assertions in tests.

## 2. Weaknesses

Ordered by severity. Evidence locations verified at review time.

### W1 — Capability binding is not pinned across the pipeline; descriptor consistency across providers is unenforced *(security-relevant)*
`AtlasExecutionGateway.submit` resolves the capability **three separate times** (verifier
`get`, permission manager `get`, gateway `resolve` at step 5). Between the permission
verdict and execution, a hot `bind`/`set_enabled` can change which binding wins — and
`AtlasCapabilityRegistry.bind` (`capabilities.py`) never checks that a new provider's
descriptor is compatible with existing providers of the same capability name. Two
providers may declare **different permission classes for the same capability**; the
verdict can be computed against one descriptor while a different provider's executor runs.
Low likelihood today (no hot plugin loading yet), but this is exactly the class of gap
that becomes exploitable the moment plugin code loading ships.

### W2 — `Action.parameters` immutability is shallow, and the gateway does not deliver the defensive copy the model promises *(security-relevant)*
`actions.py` docstring: parameters are "copied defensively by the future gateway before
use." Verified: `runtime/gateway.py` performs **no copy** (the only `model_copy` is on
results). The confirmation hash is computed over the live dict at confirm time; a producer
retaining a reference to that dict can mutate it during the confirmation `await`, so the
executor may receive contents that differ from what the user approved — partially
defeating the hash-binding defense from the inside.

### W3 — An executed action can go unrecorded if the audit write fails *(integrity)*
Pipeline order is execute → audit. If `audit.append` raises (disk full, locked DB), the
side effect has already happened, `submit` propagates an exception, the caller never sees
a result — and may retry a non-idempotent action. The charter's "audit before the caller
sees the result" is honored, but the stronger invariant — *no consequential action without
a durable record* — needs a write-ahead intent record (append RUNNING before execution,
append outcome after).

### W4 — Runtime components are wired to concrete classes despite the protocols existing *(coupling)*
`AtlasExecutionGateway.__init__` types its collaborators as `AtlasPermissionManager`,
`AtlasActionVerifier`, `SqliteAuditLog`, `ConfirmationEngine`; `AtlasPermissionManager`
takes `AtlasPolicyEngine` — while `PermissionManager`, `ActionVerifier`, `AuditLog`,
`PolicyEngine` protocols sit unused in `atlas/execution/`. The tests already pay for
this: `test_internal_error_denies` must **subclass** `AtlasPolicyEngine` with a
`type: ignore[override]` to fake it. This contradicts the project's own hexagonal rule
and makes the planned grant-aware permission manager a signature change instead of a
drop-in.

### W5 — Duplicate responsibility claims: `atlas/security/` vs `atlas/runtime/` *(consistency)*
`security/permissions.py` still says it will implement
`atlas.execution.permissions.PermissionManager`; `security/audit.py` claims the audit
store. Both now live in `atlas/runtime/`. Two packages claim one responsibility on paper;
the next contributor won't know which home is real.

### W6 — Documentation drift *(consistency)*
Verified stale statements: `docs/architecture/action-dsl.md` — "No parser and no executor
exist yet"; `execution/gateway.py`, `execution/audit.py`, `execution/registry.py` module
docstrings — "TODO(next phase): implement" (implemented); `migration-notes.md` roadmap
still lists gateway/permission/audit implementations as the *next* milestone's step ①.

### W7 — Trust marking is cooperative *(design gap, acceptable now)*
`ActionContext.trust` defaults to `TRUSTED` and is set by whoever constructs the context.
The untrusted-provenance policy is only as good as honest context construction; nothing
enforces it. Fine while all producers are first-party tests; must be owned by a context
factory before the AI/browser milestones (the components that actually introduce
untrusted content).

### W8 — Minor mechanics
(a) `CliConfirmationProvider` timeout leaves a thread blocked on `input()` holding stdin
(known `asyncio.to_thread` limitation; harmless in dev, wrong for production surfaces).
(b) Confirmation denial conflates "refused" and "timed out" in one reason string —
the audit record loses a distinction it will want later.
(c) The gateway's "capability became unavailable" branch is near-unreachable (verifier
already checks) — intentional defense-in-depth, but undocumented as such.
(d) `AtlasRuntime` exposes `capabilities` and `gateway` as public mutable attributes —
the full registry (including `set_enabled`, `unbind`) is available to anything holding
the runtime. The plugin SDK milestone must introduce a narrowed capability-registration
facade.

## 3. Risks

| # | Risk | Likelihood | Impact | Driven by |
|---|---|---|---|---|
| R1 | Provider swap mid-pipeline executes under a verdict for a different descriptor once hot plugin loading ships | Low now, Medium at plugin milestone | High | W1 |
| R2 | Producer-side parameter mutation after confirmation bypasses the approved contents | Low (requires malicious first-party producer today) | High | W2 |
| R3 | Unrecorded consequential action on audit-write failure; retry of non-idempotent effects | Low | High | W3 |
| R4 | Concrete coupling turns the standing-grants permission manager and future policy sources into invasive changes | Medium | Medium | W4 |
| R5 | Contributors implement security services in the wrong package / duplicate them | Medium | Low | W5, W6 |
| R6 | Untrusted content enters with TRUSTED default once browser/AI land | Medium (at that milestone) | High | W7 |
| R7 | Per-action sqlite commit + 5–7 awaited events per action become a throughput ceiling for bulk workflows | Low (desktop scale) | Low | design |

## 4. Recommendations

### Fix before the next milestone starts (small, targeted — no redesign)

1. **Pin the binding (W1):** resolve once, before the permission check; carry the
   `CapabilityBinding` through the pipeline; classify from *that* binding's descriptor;
   execute *that* executor. Additionally, `bind()` should reject a provider whose
   `permission_class` differs from already-bound providers of the same capability
   (or adopt strictest-wins, explicitly).
2. **Deliver the promised defensive copy (W2):** deep-copy/canonicalize `parameters` and
   `metadata` into plain immutable structures at `submit()` entry, so hash, verdict,
   confirmation, and executor all see the same frozen contents. One helper, ~15 lines.
3. **Write-ahead audit intent (W3):** for above-SAFE actions, append an intent record
   (status RUNNING) before execution and the outcome record after; wrap outcome-append
   failure into the result (`error` + CRITICAL log + degraded runtime health) instead of
   raising past an already-performed effect.
4. **Re-type constructor parameters to the execution protocols (W4):** gateway takes
   `PermissionManager`/`ActionVerifier`/`AuditLog`; permission manager takes
   `PolicyEngine`. The registry needs `resolve()` added to a runtime-side protocol.
   Pure signature change; tests lose their subclass hack.
5. **Reconcile the paper trail (W5, W6):** update `security/` placeholders to point at
   `runtime/` (scoping `security/` to encryption + sandbox + future grant store), delete
   the three stale `TODO(next phase)` notes, fix `action-dsl.md` and the migration-notes
   roadmap.

Estimated effort for all five: roughly one developer-day, fully covered by adjusting the
existing test harness (which already tests every affected path).

### Schedule into upcoming milestones (do not block on them)

6. Context factory owning `ActionContext` construction with enforced trust marking —
   land with the AI/context-manager work (W7/R6).
7. Narrow plugin-facing surface: a registration facade instead of raw
   `runtime.capabilities` — land with the plugin SDK (W8d).
8. Distinguish refusal vs timeout in confirmation outcomes and audit detail (W8b).
9. Replace the CLI provider's blocking `input()` with a cancellable readline before any
   production surface uses it (W8a).
10. Audit batching / transactional-outbox evaluation when workflows introduce bulk
    actions (R7).

## 5. Readiness verdict

**CONDITIONALLY READY.**

The runtime's architecture is sound where it matters most: the mandatory pipeline is
structurally enforced, failure semantics are fail-closed and tested, the dependency
graph is clean, and nothing in the next milestone requires redesigning it. None of the
findings invalidate the design — W1–W3 are gaps *inside* a correct structure, of the
kind this review exists to catch while they are one-day fixes rather than retrofits.

**Condition:** complete recommendations 1–5 (binding pinning, defensive copy,
write-ahead audit, protocol-typed wiring, documentation reconciliation) before feature
work of the conversational-loop milestone begins. Items 6–10 are tracked debt with
explicit landing milestones and do not gate.

*End of review.*
