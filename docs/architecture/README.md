# Atlas Architecture — Layer Guide

This guide documents the architectural expansion added on top of the tested foundation
(nothing from the foundation was removed, renamed, or behaviorally changed). It reflects
the charter (`PROJECT-CHARTER.md`, authoritative) and the SDS (`ATLAS-SDS.md`).

## Layer map

```
┌──────────────────────────────────────────────────────────────────────┐
│ SURFACES        ui/ · api/ (REST, WebSocket, IPC — thin clients)     │
├──────────────────────────────────────────────────────────────────────┤
│ INTELLIGENCE    agents/ (planner, reasoning, memory, research, ...)  │
│                 prompts/ (versioned Markdown packs — data, not code) │
├──────────────────────────────────────────────────────────────────────┤
│ EXECUTION       execution/ (Action DSL, gateway, permissions,        │
│                 verifier, registry, policies, audit)                 │
│                 workflows/ (declarative YAML definitions)            │
├──────────────────────────────────────────────────────────────────────┤
│ INTEGRATION     providers/ (ai, stt, tts, browser, ocr, vision,      │
│                 storage — vendor adapters behind protocols)          │
│                 plugins/ (framework) + repo-root plugins/ (installs) │
├──────────────────────────────────────────────────────────────────────┤
│ PLATFORM        core/ · events/ · config/ · database/ · interfaces/  │
│                 models/ · security/ · telemetry/ · utils/            │
└──────────────────────────────────────────────────────────────────────┘
```

Dependency rules (enforced by review; import-linter contracts planned):

1. Vendor SDKs are imported **only** inside the matching `providers/<kind>/<vendor>` adapter.
2. Nothing invokes a side effect except through the Execution Gateway (`execution/gateway.py`).
3. Agents and AI output produce `Action` objects — never function calls (`execution/actions.py`).
4. Surfaces (`ui/`, `api/`) contain no business logic; they consume APIs and events.
5. Prompts and workflows are data files; Python never embeds prompt text or workflow steps.

## Package responsibilities (added in this expansion)

| Package | Responsibility | Status |
|---|---|---|
| `atlas/execution/` | Universal Action Model / AIS + all execution-path contracts: gateway, permissions (SAFE/MODERATE/DANGEROUS/CRITICAL), verifier, capability registry, policy engine, audit | **Contracts + AIS implemented** |
| `atlas/runtime/` | **Implemented** execution core: runtime manager, gateway pipeline, multi-provider capability registry, permission/policy/confirmation engines, hash-chained audit store, background tasks (see [runtime-core.md](runtime-core.md)) | **Implemented & tested** |
| `atlas/providers/` | Common `Provider` contract + per-kind protocols (AI, STT, TTS, browser, OCR, vision, storage). OpenAI → `ai/`; Cartesia → `stt/` **and** `tts/`; Playwright → `browser/`; EasyOCR → `ocr/`; OpenCV → `vision/`; ChromaDB → `storage/` | **Protocols & models implemented; adapters TODO** |
| `atlas/agents/` | Declarative `AgentSpec` + typed `AgentTask`/`AgentResult`; subpackages per role (planner, conversation, memory, vision, browser, automation, research, reasoning) | **Contracts implemented; runtime TODO** |
| `atlas/prompts/` | Versioned Markdown prompt packs per agent role (format spec in its README) | **Structure & format spec; packs land with agents** |
| `atlas/workflows/` | Declarative YAML workflow definitions (format spec in its README) | **Structure & format spec; engine TODO** |
| `atlas/security/` | Future services: permission manager, policy engine, audit store, encryption at rest, plugin sandbox — implementing the `execution/` contracts | **Placeholders with responsibilities documented** |
| `atlas/telemetry/` | Local-first metrics: pipeline latencies, startup timing, CPU/RAM, plugin metrics | **Placeholders** |
| `atlas/api/` | Local-only REST / WebSocket / IPC surfaces for thin UI clients | **Placeholders** |

## Future integration points (where the next milestones plug in)

| Coming feature | Plugs into |
|---|---|
| OpenAI adapter | `providers/ai/` — implement `AIProvider`; register with the future provider router |
| Cartesia STT/TTS | `providers/stt/` + `providers/tts/` — one vendor module satisfying both protocols |
| Voice pipeline | `atlas/voice/` consumes STT/TTS protocols; emits transcripts as events |
| First executable capability | `CapabilityDescriptor` + `ActionExecutor` bound to the gateway — **which must be implemented first** |
| Permission manager & audit | `security/permissions.py`, `security/audit.py` implementing `execution/` protocols; audit mirrors to the existing `logs/security.log` stream |
| Memory (ChromaDB) | `providers/storage/` `VectorStoreProvider`; memory agent in `agents/memory/` |
| Plugin code loading | Plugin manager binds plugin capabilities to the gateway via the SDK |
| Dashboard/tray | `api/websocket.py` streaming bus events; `ui/` stays a thin client |

## Related documents

- [Execution pipeline](execution-pipeline.md) — the end-to-end request flow
- [Action DSL](action-dsl.md) — the schema AI models produce
- [Migration notes & roadmap](migration-notes.md) — what changed and what's next
