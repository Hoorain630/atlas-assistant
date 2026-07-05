# The Execution Pipeline

Every future Atlas interaction — voice, text, UI, API, scheduled routine — flows through
one pipeline. **No stage may be skipped**; the gateway is the only holder of executors,
so skipping is structurally impossible, not merely forbidden.

```
User
 ↓
Voice / Text / UI / API            (input surfaces — modality adapters only)
 ↓
Intent Detection                   (what kind of request; slots; confidence)
 ↓
Planner                            (intent → DAG of Actions; delegation to agents)
 ↓
Reasoning                          (bounded analysis where flagged; read-only tools)
 ↓
Verification                       (deterministic pre-flight; execution/verifier.py)
 ↓
Permission Manager                 (classify → policy escalation → verdict; fail closed)
 ↓
Execution Gateway                  (confirmation binding, undo snapshot, dispatch)
 ↓
Plugin                             (the bound ActionExecutor performs the capability)
 ↓
Result Validation                  (declared postconditions → ActionResult.validated)
 ↓
Memory                             (async episode/preference update — never blocks)
 ↓
Response                           (user-appropriate phrasing → TTS / UI)
```

## Stage responsibilities and contracts

| Stage | Contract (already defined) | Notes |
|---|---|---|
| Input surfaces | bus events (`stt.transcript.final`, future `api.*`) | Voice is not special: a typed UI command enters identically |
| Intent detection | future `atlas/ai` module | Low confidence → clarification question, never a guessed side effect |
| Planner | `agents/planner` producing `Action` objects | Holds zero capabilities — literally cannot execute |
| Reasoning | `agents/reasoning`, read-only scope | May revise the plan; revised plans re-enter verification |
| Verification | `execution.verifier.ActionVerifier` → `VerificationReport` | Deterministic, no AI: schema validity, capability exists & healthy, paths resolve, scope guards |
| Permission | `execution.permissions.PermissionManager` → `PermissionVerdict` | Registry-declared class + `PolicyEngine` escalators (untrusted provenance, batch size, protected paths); **fail closed** |
| Gateway | `execution.gateway.ExecutionGateway` | Confirmation hash-bound to exact arguments (TOCTOU defense); undo snapshot for undoable capabilities; timeout + cancellation |
| Plugin | `execution.gateway.ActionExecutor` | Bound at plugin load with its `CapabilityDescriptor` |
| Result validation | postconditions → `ActionResult(validated=True)` | Unverified success is reported as unverified — never as success |
| Memory | async pipelines (later phase) | Salience-scored; never delays the response |
| Response | response generator → `providers/tts` | Sentence-chunked streaming for the latency budget |

## Cross-cutting guarantees

- **Correlation:** one `correlation_id` threads the entire trip — events, actions,
  audit records, and logs reconstruct any interaction end-to-end.
- **Cancellation:** "Atlas, stop" cancels the correlation tree at whatever stage it
  has reached; every stage contract is cancellation-aware.
- **Audit:** MODERATE/DANGEROUS verdicts and outcomes append to the hash-chained
  audit log *before* results are returned.
- **Untrusted provenance:** content from web/files/OCR marks the context
  (`TrustLevel.UNTRUSTED`); the policy engine escalates or denies sensitive actions
  formed under it (prompt-injection defense).
