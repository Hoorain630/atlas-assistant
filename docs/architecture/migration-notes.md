# Architectural Expansion — Migration Notes & Updated Roadmap

**Change class:** additive-only architectural expansion.
**Backwards compatibility:** complete — no module removed, renamed, or behaviorally
changed; the public API of the foundation is untouched; all pre-existing tests pass
unmodified.

## What was added

| Addition | Contents |
|---|---|
| `atlas/execution/` (9 modules) | Universal Action Model (`Action`, `ActionContext`, `ActionResult`, `ActionStatus`) + contracts: `ExecutionGateway`, `ActionExecutor`, `PermissionManager`, `ActionVerifier`, `PolicyEngine`, `CapabilityRegistry`, `AuditLog`; permission classes and policy/audit models |
| `atlas/providers/` (base + 7 kinds) | Common `Provider` contract; per-kind protocols with typed models: `AIProvider` (OpenAI-ready), `STTProvider` + `TTSProvider` (Cartesia plugs into both), `BrowserProvider` (Playwright), `OCRProvider` (EasyOCR), `VisionProvider` (OpenCV/VLM), `VectorStoreProvider` (ChromaDB) |
| `atlas/agents/` (base + 8 roles) | `AgentSpec`/`AgentTask`/`AgentResult`/`Agent` contracts; placeholder packages: planner, conversation, memory, vision, browser, automation, research, reasoning |
| `atlas/prompts/` (6 categories) | Markdown prompt-pack structure + format spec; **no prompts in Python — ever** |
| `atlas/workflows/` | Declarative YAML workflow format spec (study-mode, coding-mode, gaming-mode to come) |
| `atlas/security/` (5 modules) | Documented placeholders for permission manager, policy engine, audit store, encryption at rest, plugin sandbox |
| `atlas/telemetry/` (4 modules) | Documented placeholders for performance metrics, startup timing, resource stats, plugin metrics |
| `atlas/api/` (3 modules) | Documented placeholders for local REST, WebSocket, IPC surfaces |
| Docs | This directory: layer guide, execution pipeline, Action DSL (+ generated `action-schema.json`) |
| Tests | Contract/model tests for execution, providers, agents (coverage stays above the 90 % gate) |

## Migration guidance for existing code

**None required.** Existing foundation modules (`core/`, `events/`, `config/`,
`plugins/`, `database/`) are unchanged. Forward-looking notes:

1. **New executable functionality** (any phase): define a `CapabilityDescriptor`, implement
   `ActionExecutor`, bind via the gateway — never expose a callable any other way.
2. **New external dependency**: add a protocol (if a new kind) or an adapter module under
   `providers/<kind>/<vendor>.py`; vendor imports stay inside that module.
3. **`atlas/interfaces/` vs. layer contracts**: `interfaces/` keeps cross-cutting platform
   contracts (`Service`); domain contracts now live with their layer (`execution/`,
   `providers/*`, `agents/base`). Both are import-stable.
4. **Placeholder packages** `atlas/ai/`, `atlas/voice/`, `atlas/memory/`, etc. remain the
   future *feature* homes; they will consume the provider protocols (e.g. `voice/` consumes
   `providers/stt` + `providers/tts`). No package was superseded.
5. **`execution/` vs `security/`**: `execution/` owns data contracts; `security/` will own
   the running services that implement them. When implementations land, only registration
   code (composition root) changes.

## Updated roadmap

The charter's phase names are unchanged; this expansion inserts the architectural layer
work that the conversational-loop milestone builds on.

| Milestone | Contents | Status |
|---|---|---|
| Foundation | Kernel: config, logging, DI, event bus, plugin manager, SQLite, lifecycle | ✅ done (44 tests) |
| **Architecture expansion** | Execution framework, providers, agents, prompts, workflows, security/telemetry/api scaffolding, Action DSL, pipeline docs | ✅ **this change** |
| Conversational loop (next) | Order matters: ① capability registry + gateway + permission manager + audit **implementations**; ② OpenAI adapter (`providers/ai`); ③ Cartesia STT/TTS adapters + voice pipeline; ④ intent → single-Action plans; ⑤ first SAFE capabilities (open app, read file, search) end-to-end | ⬜ |
| Platform & memory | Plugin SDK + code loading + sandbox; ChromaDB memory + RAG; multi-step plans; workflows engine + first YAML workflows; dashboard/tray via `api/` | ⬜ |
| Perception & bounded autonomy | Vision (EasyOCR/OpenCV), full multi-agent runtime, standing grants, local model adapters | ⬜ |
| Reach | MSI, mobile companion, multi-user, cross-platform ports | ⬜ |

## Compatibility verification

- Full test suite (pre-existing 44 + new contract tests) green.
- `ruff format --check`, `ruff check`, `mypy --strict`: clean.
- Coverage remains above the 90 % CI gate.
- No dependency changes (the expansion uses only pydantic + stdlib, already present).
