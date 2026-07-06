# Atlas — Architecture Specification

> **Status:** v1.0 — reference architecture. Every later phase builds against this document; changes to module boundaries, the event bus contract, or the plugin contract require updating this file first.
>
> **Name note:** the project name renders as **Atlas** throughout. If renamed, find/replace `Atlas`/`atlas` here and in the package name before Phase 0 scaffolding.

Atlas is a modular, **local-first** Windows AI assistant (Jarvis-style) in **Python 3.13**. Voice in (wake word → STT), reasoning via a multi-provider LLM layer, voice out (TTS), Windows automation, persistent memory, a PySide6 GUI, and a plugin system. Everything that *can* run locally does (STT, wake word, VAD, embeddings, storage); only LLM calls to cloud providers and Cartesia TTS leave the machine, and both have local fallbacks (Ollama/LM Studio for LLM; no local TTS in v1 — degraded text-only mode instead).

---

## 1. Modules and responsibilities

One package = one responsibility. All code lives under `src/atlas/`.

| Package | Single responsibility | Depends on |
|---|---|---|
| `atlas.core` | Kernel primitives shared by everything: **event bus**, **config** (pydantic-settings, layered YAML + `.env`), **logging setup** (Loguru), **lifecycle** (startup/shutdown ordering), **contracts** (Protocols/ports other layers implement), **errors**, **composition root** (`bootstrap.py` — the only place concrete classes are wired together). | — (stdlib + pydantic + loguru only) |
| `atlas.persistence` | SQLite ownership: connection management (WAL mode), **migrations** (versioned SQL scripts), and **repositories** (typed CRUD for conversations, messages, memory metadata, audit, settings). No business logic. | `core` |
| `atlas.llm` | The provider abstraction. Normalized types (`ChatRequest`, `ChatMessage`, `ToolSpec`, `ToolCall`, `ChatChunk`, `ChatResult`, `Usage`), one `ChatProvider` Protocol, **adapters** for Anthropic / OpenAI-compatible (OpenAI, Groq, OpenRouter, LM Studio, Ollama) / Gemini, a **ModelRouter** (named model registry, per-task model selection, failover chain, streaming, cost/token accounting). Nothing above this layer ever imports a vendor SDK. | `core` |
| `atlas.memory` | What Atlas remembers. **Short-term**: token-budgeted conversation window. **Long-term**: ChromaDB vector store (episodic + semantic collections) with local embeddings. **Consolidator**: background job that summarizes episodes into durable facts (uses `llm`). Exposes one `MemoryService` facade (`remember`, `recall`, `forget`, `context_for(prompt)`). | `core`, `persistence`, `llm` |
| `atlas.voice` | The audio pipeline: **capture/playback** (sounddevice), **wake word** (openWakeWord), **VAD** (Silero), **STT** (faster-whisper, dedicated thread), **TTS** (Cartesia streaming over WebSocket), and the **VoicePipeline** state machine (idle → listening → transcribing → speaking, with barge-in: mic monitored during TTS, speech cancels playback). Talks to the agent only through the `AssistantPort` protocol from `core.contracts` and the bus. | `core` |
| `atlas.automation` | Windows control, exposed **only as tools** with declared risk levels: app launch/focus (pywin32), window management (pywin32), input synthesis (PyAutoGUI, fallback), UI Automation via COM (pywin32 → UIA), filesystem operations, shell commands. All calls execute on one dedicated **STA thread** (COM requirement). Every tool declares `risk: safe | confirm | dangerous`. | `core` |
| `atlas.agent` | The brain: conversation loop, **tool registry** (collects tools from `automation`, `memory`, and plugins), the agentic loop (LLM call → tool calls → results → repeat), the **confirmation gate** (`confirm`/`dangerous` tools block until the user approves via GUI/voice), and prompt assembly (system prompt + memory context + conversation window). Implements `AssistantPort`. | `core`, `llm`, `memory`, `automation`, `plugins` |
| `atlas.plugins` | Plugin discovery (entry points), manifest validation, lifecycle (load → setup → start → stop), and the **public plugin API** (`atlas.plugins.api`) — the only import surface plugins may use. | `core` |
| `atlas.gui` | PySide6 shell: main chat window, system tray, voice overlay (waveform/status HUD), settings dialog, confirmation dialogs. Runs on the Qt/asyncio merged loop (qasync). Sends input via `AssistantPort`; renders updates by subscribing to the bus through one `BusBridge` (bus events → Qt signals; the *only* place threads/loops touch Qt). | `core` |
| `atlas.__main__` | Entry point: parses args, calls `core.bootstrap.run()`. | `core` |

Rules that keep the graph acyclic:

- `core` imports nothing from Atlas. Everything imports `core`.
- **Contracts live in `core.contracts`** (e.g. `AssistantPort`, `ToolProvider`, `ConfirmationPort`). `voice` and `gui` depend on the *protocol*, never on `atlas.agent` — the composition root injects the agent implementation.
- Vendor SDKs are quarantined: `anthropic`/`openai`/`google-genai` only inside `atlas.llm.adapters`; `chromadb` only inside `atlas.memory.long_term`; `pywin32`/`pyautogui` only inside `atlas.automation`; `PySide6` only inside `atlas.gui`; `cartesia`/`faster_whisper`/`openwakeword`/`sounddevice` only inside `atlas.voice`.

---

## 2. How modules communicate

Three mechanisms, each with a rule for when it applies:

| Mechanism | Used for | Rule of thumb |
|---|---|---|
| **Constructor DI** (hand-wired in `core/bootstrap.py`) | Wiring services together at startup | No DI framework, no service locator, no globals. Every service receives its dependencies as constructor args typed against `core.contracts` Protocols. One composition root; tests wire fakes the same way. |
| **Direct async calls** | Commands and request/response — an operation with one owner and a return value | "Do this and give me the answer": `agent → llm.router.stream()`, `agent → memory.recall()`, `agent → tools.execute()`, `gui/voice → assistant.submit()`. Never routed through the bus. |
| **Event bus** (in-process async pub/sub, `core.bus`) | Facts and notifications — things that happened, 0..N interested parties | "This happened, whoever cares": `voice.wake.detected`, `agent.response.delta`, `automation.tool.executed`, `app.shutdown`. Publishers never know subscribers. |

The anti-pattern to reject in review: commands over the bus ("please transcribe this") or request/response emulated with paired events. If code needs an answer, it calls a method.

**Threading model** (part of the communication contract):

- One **asyncio loop**, merged with the Qt loop via **qasync** — GUI and services share a single thread's event loop; no cross-thread Qt access.
- Blocking/CPU work leaves the loop: STT inference on a dedicated worker thread; Chroma queries and SQLite via `asyncio.to_thread`/aiosqlite; **all automation on one dedicated STA thread** (pywin32 COM requires apartment initialization; serializing automation also prevents interleaved keyboard/mouse actions).
- Audio callbacks arrive on PortAudio's thread; they hand frames to the loop with `loop.call_soon_threadsafe` into an `asyncio.Queue` — no other code runs on audio threads.

---

## 3. Dependency graph

```mermaid
graph TD
    MAIN["atlas.__main__"] --> CORE

    subgraph shell
        GUI["atlas.gui<br/>(PySide6)"]
        VOICE["atlas.voice<br/>(wake, VAD, STT, TTS)"]
    end

    subgraph brain
        AGENT["atlas.agent<br/>(loop, tools, confirmation)"]
        PLUGINS["atlas.plugins<br/>(manager + api)"]
    end

    subgraph capabilities
        LLM["atlas.llm<br/>(router + adapters)"]
        MEMORY["atlas.memory<br/>(STM + Chroma + consolidator)"]
        AUTO["atlas.automation<br/>(pywin32 / PyAutoGUI, STA thread)"]
    end

    subgraph foundation
        PERSIST["atlas.persistence<br/>(SQLite, migrations, repos)"]
        CORE["atlas.core<br/>(bus, config, logging, contracts, bootstrap)"]
    end

    GUI --> CORE
    VOICE --> CORE
    GUI -. "AssistantPort (protocol in core)" .-> AGENT
    VOICE -. "AssistantPort (protocol in core)" .-> AGENT

    AGENT --> LLM
    AGENT --> MEMORY
    AGENT --> AUTO
    AGENT --> PLUGINS
    AGENT --> CORE

    PLUGINS --> CORE
    LLM --> CORE
    MEMORY --> PERSIST
    MEMORY --> LLM
    MEMORY --> CORE
    AUTO --> CORE
    PERSIST --> CORE
```

Dashed arrows are protocol-mediated: the module imports only the Protocol from `core.contracts`; `bootstrap.py` injects the concrete agent. Solid arrows are real import dependencies. There are no cycles; `core` is the only shared root.

---

## 4. Folder tree

```
atlas/
├── pyproject.toml              # Poetry 2.x; deps, extras, tool config (ruff, mypy, pytest)
├── poetry.lock
├── README.md
├── ARCHITECTURE.md             # this file
├── .env.example                # ANTHROPIC_API_KEY=, OPENAI_API_KEY=, CARTESIA_API_KEY=, ...
├── .gitignore                  # .env, data/, logs/, models/
├── .pre-commit-config.yaml     # ruff (lint+format), mypy
├── .github/
│   └── workflows/ci.yml        # lint + typecheck + test on push/PR (windows-latest)
├── config/
│   ├── default.yaml            # base config, committed
│   ├── development.yaml        # overlay, committed
│   └── production.yaml         # overlay, committed
├── data/                       # runtime, gitignored: atlas.db, chroma/
├── logs/                       # runtime, gitignored: atlas_{time}.log (JSON, rotated)
├── models/                     # runtime, gitignored: whisper + wake word model downloads
├── plugins/                    # user-installed out-of-tree plugins (each: manifest.toml + package)
├── scripts/
│   ├── check.ps1               # ruff + mypy + pytest, one command
│   └── fetch_models.py         # download whisper / openwakeword models on first run
├── src/
│   └── atlas/
│       ├── __init__.py
│       ├── __main__.py         # python -m atlas / `atlas` script → core.bootstrap.run()
│       ├── core/
│       │   ├── bus.py          # EventBus, Event, Subscription
│       │   ├── config.py       # Settings models + layered loader (YAML + env)
│       │   ├── logging.py      # Loguru sinks: rotating JSON file + stderr
│       │   ├── lifecycle.py    # ordered startup/shutdown of services
│       │   ├── contracts.py    # AssistantPort, ToolProvider, ConfirmationPort, ...
│       │   ├── errors.py       # AtlasError hierarchy
│       │   └── bootstrap.py    # composition root: build everything, run
│       ├── persistence/
│       │   ├── database.py     # aiosqlite connection, WAL, pragmas
│       │   ├── migrations/     # 0001_init.sql, 0002_....sql (applied in order)
│       │   └── repositories/   # conversations.py, messages.py, memory_items.py, audit.py, settings.py
│       ├── llm/
│       │   ├── types.py        # ChatRequest/ChatMessage/ToolSpec/ToolCall/ChatChunk/Usage
│       │   ├── provider.py     # ChatProvider Protocol
│       │   ├── router.py       # ModelRouter: registry, selection, failover, accounting
│       │   ├── errors.py       # normalized ProviderError taxonomy (retryable vs not)
│       │   └── adapters/
│       │       ├── anthropic.py        # anthropic SDK
│       │       ├── openai_compat.py    # openai SDK + base_url: OpenAI/Groq/OpenRouter/LM Studio/Ollama
│       │       └── gemini.py           # google-genai SDK
│       ├── memory/
│       │   ├── service.py      # MemoryService facade
│       │   ├── short_term.py   # ConversationWindow (token-budgeted)
│       │   ├── long_term.py    # ChromaStore: collections, embed, query
│       │   ├── consolidator.py # background episodic→semantic summarization
│       │   └── types.py        # MemoryItem, RecallResult
│       ├── voice/
│       │   ├── pipeline.py     # VoicePipeline state machine + barge-in
│       │   ├── audio.py        # sounddevice capture/playback ↔ asyncio queues
│       │   ├── wake.py         # openWakeWord detector
│       │   ├── vad.py          # Silero VAD segmenter
│       │   ├── stt.py          # faster-whisper engine (worker thread)
│       │   └── tts.py          # Cartesia streaming client (WebSocket)
│       ├── automation/
│       │   ├── executor.py     # the STA worker thread all tools run on
│       │   ├── tools.py        # ToolProvider impl: collects + risk-annotates the tools below
│       │   ├── apps.py         # launch/focus/close applications
│       │   ├── windows.py      # window enumeration/geometry (pywin32)
│       │   ├── input.py        # keyboard/mouse synthesis (PyAutoGUI)
│       │   ├── uia.py          # UI Automation via COM (pywin32)
│       │   ├── fs.py           # file search/read/move (scoped to allowed roots)
│       │   └── shell.py        # command execution (dangerous, always confirm)
│       ├── agent/
│       │   ├── service.py      # AssistantService (implements AssistantPort)
│       │   ├── loop.py         # agentic loop: LLM ↔ tools until final answer
│       │   ├── tools.py        # ToolRegistry: registration, schema export, dispatch
│       │   ├── confirm.py      # ConfirmationGate (bus round-trip to GUI/voice, timeout=deny)
│       │   └── prompts/        # system.md + templates, versioned in git
│       ├── plugins/
│       │   ├── manager.py      # discovery (entry points + plugins/ dir), lifecycle FSM
│       │   ├── api.py          # AtlasPlugin, PluginContext, PluginTool — the public surface
│       │   └── manifest.py     # manifest.toml schema + validation
│       └── gui/
│           ├── app.py          # QApplication + qasync loop bootstrap
│           ├── bridge.py       # BusBridge: bus events → Qt signals
│           ├── main_window.py  # chat view, input box, status bar
│           ├── tray.py         # system tray icon + menu
│           ├── overlay.py      # voice HUD (listening/speaking indicator)
│           ├── confirm_dialog.py
│           ├── settings_dialog.py
│           └── resources/      # icons, qss theme
└── tests/
    ├── conftest.py             # fake providers, in-memory bus, tmp DB fixtures
    ├── unit/                   # mirrors src/atlas/ package layout
    ├── integration/            # bus+agent+fake-LLM flows, DB migrations, plugin loading
    └── e2e/                    # scripted text-in→tool→text-out runs (no audio, no real LLM)
```

---

## 5. Startup sequence

`python -m atlas` → `core.bootstrap.run()`:

1. **Parse CLI args** (`--config`, `--profile dev|prod`, `--no-voice`, `--no-gui`, `--log-level`).
2. **Load configuration**: `config/default.yaml` → profile overlay → environment variables / `.env` (secrets only live here). Validate into typed pydantic `Settings`; fail fast with a readable error on any invalid key.
3. **Initialize logging**: Loguru sinks (rotating JSON file in `logs/`, colorized stderr in dev). From here on, everything is logged.
4. **Single-instance guard**: acquire a lock file in `data/`; if held, forward the invocation to the running instance and exit.
5. **Open persistence**: connect SQLite (`data/atlas.db`, WAL mode), run pending migrations in order inside a transaction, record schema version.
6. **Start the event bus** (trivially — it's in-process; this registers diagnostics and the audit subscriber that mirrors selected topics to the `audit` table).
7. **Construct services** (composition root, DI only — nothing does I/O in its constructor):
   config → bus → repositories → `ModelRouter` (+ adapters for configured providers) → `MemoryService` (Chroma opens lazily on first use) → `AutomationExecutor` (STA thread spawned, idle) → `ToolRegistry` ← automation tools + memory tools → `ConfirmationGate` → `AssistantService`.
8. **Load plugins**: discover (entry points + `plugins/` dir) → validate manifests → for each enabled plugin: `setup(ctx)` then `start()`. A plugin failure is logged and quarantines that plugin — never aborts startup. Plugin tools land in the `ToolRegistry`.
9. **Start the voice pipeline** (unless `--no-voice`): open the input stream, load wake-word + VAD models (fast), begin wake-word monitoring. The Whisper model loads lazily on first wake to keep cold start under ~3 s; `scripts/fetch_models.py` has already downloaded weights.
10. **Start the GUI** (unless `--no-gui`): `QApplication` + qasync merged loop, tray icon, main window (starts hidden in tray unless `--show`), `BusBridge` subscribes to UI topics.
11. **Publish `app.ready`** on the bus (GUI shows "ready", voice plays an earcon). Lifecycle manager now `await`s the shutdown signal.
12. **Shutdown** (tray "Quit", SIGINT, or WM_CLOSE) reverses the order: `app.shutdown` published → voice pipeline stops (streams closed) → plugins `stop()` → agent drains/cancels in-flight loop → consolidator flushes → automation STA thread joined → Chroma/SQLite closed → logs flushed. Hard timeout of 5 s per phase; anything slower is logged and abandoned.

Failure policy at startup: steps 1–5 are fatal on error (can't run without config/DB); steps 8–10 degrade (a broken plugin, missing mic, or headless session leaves a functional text-only assistant).

---

## 6. Event bus design

In-process, async-first pub/sub in `core.bus`. Not a message broker — no persistence, no cross-process delivery (a future IPC layer would bridge selected topics).

**Event envelope** (frozen dataclass):

```
Event(
    topic: str,             # dot-separated, e.g. "voice.stt.final"
    payload: Mapping,       # JSON-serializable; typed payload classes per topic
    id: str,                # uuid7 — sortable, unique
    ts: datetime,           # UTC, assigned by the bus
    source: str,            # publishing module, e.g. "voice.pipeline"
    correlation_id: str,    # ties a whole interaction together (wake → ... → tts)
)
```

**Contract:**

- **Topics** are `domain.entity.action`, past tense for facts (`agent.response.completed`). Subscriptions support trailing wildcards: `agent.*`, `*` (diagnostics/audit only).
- **Delivery**: at-most-once, in-process, to all subscribers registered at publish time. `publish()` never blocks the publisher: each subscriber has its own bounded `asyncio.Queue` (default 256) drained by its own task.
- **Ordering**: FIFO per subscriber per topic. No ordering guarantees across topics or across subscribers.
- **Error isolation**: an exception in a handler is caught, logged with the event id, and counted; it never affects the publisher or other subscribers. A handler failing repeatedly (threshold in config) gets its subscription suspended and a `bus.subscriber.suspended` event published.
- **Backpressure**: on full queue, default policy `drop_oldest` + warn (correct for UI-refresh streams like response deltas); subscribers may opt into `block` (audit) — never the publisher's concern.
- **Typing**: each topic has a payload dataclass in the owning module; the bus itself is untyped but a test asserts every published topic is declared in the registry below.
- **Sync bridge**: `publish_threadsafe()` for non-loop threads (audio callback, STA thread) — wraps `loop.call_soon_threadsafe`.

**Core topic registry** (owning module publishes; anyone subscribes):

| Topic | Publisher | Payload (abridged) |
|---|---|---|
| `app.ready` / `app.shutdown` | core.lifecycle | — |
| `voice.wake.detected` | voice.wake | model, score |
| `voice.stt.partial` / `voice.stt.final` | voice.stt | text, duration, language |
| `voice.state.changed` | voice.pipeline | idle\|listening\|thinking\|speaking |
| `voice.tts.started` / `voice.tts.finished` / `voice.tts.barged` | voice.tts | utterance id |
| `agent.turn.started` / `agent.turn.completed` | agent.service | conversation_id, correlation_id |
| `agent.response.delta` / `agent.response.completed` | agent.loop | text delta / full text, usage |
| `agent.tool.requested` / `agent.tool.completed` / `agent.tool.failed` | agent.tools | tool, args (redacted), result summary, risk |
| `agent.confirmation.required` / `agent.confirmation.resolved` | agent.confirm | request id, tool, args, approved |
| `llm.request.completed` / `llm.provider.failed` | llm.router | provider, model, latency, tokens, cost / error class |
| `memory.item.stored` / `memory.consolidation.completed` | memory | item id / counts |
| `plugin.loaded` / `plugin.failed` / `plugin.stopped` | plugins.manager | plugin id, version, error |
| `gui.visibility.changed` | gui | shown\|hidden\|tray |

The **audit subscriber** (registered in step 6 of startup) persists `agent.tool.*`, `agent.confirmation.*`, and `llm.request.completed` to SQLite — this is how "log agent decisions and tool calls" is enforced structurally rather than by convention.

**Confirmation round-trip** (the one place that looks like request/response but is legitimately bus-shaped, because *any* surface may answer): `ConfirmationGate` publishes `agent.confirmation.required` and awaits an internal future keyed by request id; GUI dialog and/or voice prompt render it; whichever surface resolves first calls `gate.resolve(id, approved)`; timeout (config, default 30 s) resolves to **deny**.

---

## 7. Memory architecture

Three tiers, one facade (`MemoryService`). The agent never touches Chroma or SQL directly.

**Tier 1 — Short-term (working memory).** `ConversationWindow`: the current conversation's recent turns held in process, trimmed to a token budget (config, default 8k tokens measured by the active model's rough tokenizer). Every turn is *also* appended to SQLite immediately (crash-safe transcript); the window is rebuilt from SQLite on restart. Trimmed-out spans are summarized (cheap/local model via the router's `summarize` route) and the summary is prepended as a synthetic context message — the window degrades gracefully instead of forgetting mid-conversation.

**Tier 2 — Long-term vector memory (ChromaDB).** `PersistentClient` at `data/chroma/`. Local embeddings via Chroma's bundled ONNX MiniLM default (`all-MiniLM-L6-v2`) — no API calls, embedding stays local-first; the embedding function name is stored per collection and changing it requires a re-index migration. Collections:

| Collection | Contents | Written by |
|---|---|---|
| `episodic` | Per-conversation summaries and salient exchanges ("what happened") | consolidator, after conversations idle |
| `semantic` | Durable extracted facts and preferences ("what is true": "user's client X uses Shopify") | consolidator + explicit "remember this" tool |
| `documents` | Chunked user-provided files (RAG) | document-ingest tool (chunking: ~512 tokens, 64 overlap) |

Each vector's metadata carries `sqlite_id`, `kind`, `created_at`, `conversation_id`, `importance`, `last_accessed` — SQLite remains the source of truth for the text; Chroma is a queryable index of it.

**Tier 3 — Structured store (SQLite, `data/atlas.db`).** Canonical records + audit. Rough schema (final DDL lives in `persistence/migrations/`):

```sql
conversations(id TEXT PK, title TEXT, started_at, ended_at, summary TEXT)
messages(id TEXT PK, conversation_id FK, role TEXT, content TEXT,
         tool_calls_json TEXT, tokens INT, created_at)
memory_items(id TEXT PK, kind TEXT CHECK(kind IN ('episodic','semantic','document_chunk')),
             text TEXT, source_conversation_id FK NULL, importance REAL,
             created_at, last_accessed_at, access_count INT, chroma_collection TEXT)
tool_audit(id TEXT PK, correlation_id TEXT, tool TEXT, args_json TEXT,
           risk TEXT, confirmed INT NULL, result_summary TEXT, error TEXT NULL,
           duration_ms INT, created_at)
llm_audit(id TEXT PK, correlation_id TEXT, provider TEXT, model TEXT,
          input_tokens INT, output_tokens INT, cost_usd REAL, latency_ms INT, created_at)
settings(key TEXT PK, value_json TEXT, updated_at)
schema_version(version INT)
```

**Recall path** (`context_for(prompt)`): embed the prompt → query `semantic` and `episodic` (top-k 5 each, distance-thresholded) → re-rank by `0.6·similarity + 0.25·recency + 0.15·importance` → dedupe → render into a bounded "Relevant memory" block (≤1.5k tokens) in the system prompt. Retrieved items get `last_accessed`/`access_count` bumped (feeds importance decay).

**Consolidation** (background, off the hot path): when a conversation idles >10 min or closes, the consolidator asks a cheap model to (a) summarize the episode → `episodic`, and (b) extract candidate durable facts → `semantic`, deduplicating against near-neighbors (similarity > 0.92 = update instead of insert). Runs are logged; failures retry with backoff and never block conversation flow. `forget(query|id)` deletes from both stores (and is itself a `confirm`-risk tool).

---

## 8. Plugin interface

Plugins extend Atlas with tools, event handlers, and background services — **without** importing anything outside `atlas.plugins.api` (enforced by review + a lint rule, not a sandbox; v1 plugins are trusted code, and the manifest's declared permissions are surfaced to the user at install time).

**Discovery** — two sources, same contract:
1. Installed packages exposing the entry point group `atlas.plugins` (pip/Poetry-installed).
2. Directories under `plugins/`, each containing `manifest.toml` + a package.

**Manifest** (`manifest.toml`, validated by `plugins/manifest.py`):

```toml
[plugin]
id = "spotify-control"            # unique, kebab-case
name = "Spotify Control"
version = "0.3.0"                 # semver
entry = "spotify_control.plugin:SpotifyPlugin"
atlas_api = "1"                   # plugin API major version; mismatch → refuse to load
description = "Play/pause and search Spotify."

[permissions]                      # declared surface, shown to the user
tools = true                      # registers agent tools
network = true                    # makes outbound calls
bus_publish = ["plugin.spotify.*"]   # only its own namespace
config_keys = ["client_id"]       # config section it reads

[requirements]
python = ">=3.13"
```

**Contract** (`atlas.plugins.api` — signatures are the spec; no other surface is stable):

```python
class AtlasPlugin(Protocol):
    async def setup(self, ctx: PluginContext) -> None: ...   # register tools/subscriptions; no I/O side effects
    async def start(self) -> None: ...                       # begin background work (optional)
    async def stop(self) -> None: ...                        # release everything; must complete < 5 s

class PluginContext:
    plugin_id: str
    config: Mapping[str, Any]          # the plugin's own config section (config/*.yaml → [plugins.<id>])
    data_dir: Path                     # data/plugins/<id>/ — its only writable location
    log: Logger                        # loguru child, tagged with plugin id

    def register_tool(self, tool: PluginTool) -> None: ...
    def subscribe(self, topic_pattern: str, handler: Callable[[Event], Awaitable[None]]) -> Subscription: ...
    async def publish(self, topic: str, payload: Mapping) -> None: ...   # must match manifest bus_publish namespace

@dataclass(frozen=True)
class PluginTool:
    name: str                          # exposed to the LLM as "<plugin_id>.<name>"
    description: str                   # the LLM reads this — write it prescriptively
    parameters: dict                   # JSON Schema (object, additionalProperties: false)
    risk: Literal["safe", "confirm", "dangerous"]
    handler: Callable[..., Awaitable[str | dict]]
```

**Lifecycle FSM**: `discovered → validated → setup → started → stopped`, with `failed` reachable from any state. Failure quarantines the plugin (recorded in `settings`, shown in GUI) and publishes `plugin.failed`; it never crashes the host. Tool calls into plugins run with a per-call timeout (default 30 s) and their exceptions surface to the agent as tool errors, not crashes. Tool name collisions are prevented by the mandatory `<plugin_id>.` prefix.

**Versioning**: `atlas_api = "1"` is the compatibility contract. Breaking changes to `api.py` bump the major; the manager refuses mismatched plugins with a clear message.

---

## 9. Library selections (verified current, July 2026)

Verified against PyPI/GitHub/vendor docs on 2026-07-06 — not assumed from training data. Pins say "≥ current minor, < next major" in `pyproject.toml`.

| Subsystem | Pick | Verified status | Why this one |
|---|---|---|---|
| Language | **Python 3.13** | Supported by every lib below (PySide6 6.10+ supports 3.13; CTranslate2 4.8.1 ships 3.13 wheels). **Not 3.14** — PySide6 support lands in Qt 6.11+ and parts of the native stack lag. | Mandated; freethreaded build **off** (native extensions here aren't validated for it). |
| GUI | **PySide6 ~6.11** (6.11.1, May 2026) | Actively released by Qt | Mandated. Official Qt bindings, LGPL. |
| Qt ↔ asyncio | **qasync** (CabbageDevelopment) | Maintained; the successor to quamash/asyncqt | One merged event loop is the backbone of §2. Qt's own `QtAsyncio` exists but is still maturing and lacks full loop-policy coverage; qasync is the battle-tested choice. Revisit when QtAsyncio exits tech-preview quality. |
| LLM layer | **Official SDKs behind our own `ChatProvider` protocol**: `anthropic`, `openai`, `google-genai` | All current. ⚠️ `google-generativeai` is **deprecated** (since Nov 2025) — `google-genai` is the unified replacement. | Three SDKs cover all seven targets: `openai` with `base_url` override speaks to OpenAI, **Groq**, **OpenRouter**, **LM Studio**, and **Ollama** (all OpenAI-compatible endpoints), so one `openai_compat` adapter serves five providers. Rejected **LiteLLM**: it *is* one interface, but it's a heavy dependency with its own release churn sitting exactly where our thin router already is; we'd still need our own types for streaming + tool-call normalization. Default cloud model: `claude-opus-4-8` (Anthropic); default local: whatever Ollama tag the user configures. |
| STT | **faster-whisper** (SYSTRAN) on **CTranslate2 4.8.x** | CT2 4.8.1 published 3.13 wheels (Jul 2026); ecosystem active | Mandated "local Whisper"; faster-whisper is ~4× faster than `openai/whisper` at equal accuracy, CPU int8 viable, GPU optional. `whisper.cpp` bindings are the fallback if CT2 ever stalls. Model: `small`/`distil-small.en` default, configurable. |
| Wake word | **openWakeWord** | Actively maintained OSS | Local-first and free; runs many models in real time on modest CPU. **Porcupine** (Picovoice) is the documented commercial alternative if false-accept/reject rates disappoint — the `wake.py` interface is written so swapping is one adapter. |
| VAD | **silero-vad 6.x** (6.2.1, Feb 2026) | Active; supports Py 3.8–3.15 | De-facto standard local VAD; gates STT so Whisper only sees speech. ONNX runtime, no torch requirement. |
| Audio I/O | **sounddevice** (PortAudio) | Maintained | Callback-based capture/playback with NumPy buffers; cleaner API than PyAudio and reliably wheeled on Windows. |
| TTS | **cartesia ≥3.3** (3.3.0, Jul 2026) | Active, official SDK | Mandated. WebSocket streaming + input-streaming endpoints give low first-audio latency and clean cancellation for barge-in. |
| Vector store | **chromadb ~1.5** (1.5.9, May 2026) | Active; 1.x line is the post-Rust-rewrite core | Mandated. `PersistentClient`, bundled local ONNX embeddings (keeps embedding offline), weekly release cadence. |
| Embeddings | Chroma bundled **all-MiniLM-L6-v2 (ONNX)** | Ships with chromadb | Zero extra deps, fully local. Upgrade path: `sentence-transformers` model via Chroma's embedding-function interface if recall quality needs it. |
| Structured store | **SQLite** via **aiosqlite** + hand-written SQL migrations | stdlib engine; aiosqlite maintained (omnilib) | Mandated SQLite. No ORM: the schema is small, repositories are explicit, and Alembic/SQLAlchemy would be the heaviest thing in the app for no query complexity. WAL mode for GUI+background writers. |
| Windows automation | **pywin32** (primary: apps, windows, COM/UIA) + **PyAutoGUI** (fallback input synthesis) | pywin32 actively released; PyAutoGUI stable but slow-moving — treated as a thin, replaceable layer | Mandated pair. Structured control goes through pywin32 (COM → UIA) because coordinate-based PyAutoGUI is brittle; PyAutoGUI remains for apps UIA can't reach. `pywinauto` (0.6.8) was considered for nicer UIA ergonomics but its maintenance cadence is uncertain — noted as optional sugar, not a foundation. |
| Logging | **loguru 0.7.x** (0.7.3) | Maintained (slow, stable cadence); 3.13-compatible | Mandated. One rotating JSON sink + stderr sink configured in `core.logging`; `logging` stdlib intercepted so third-party libs flow through it. |
| Packaging | **Poetry 2.4.x** (2.4.1, May 2026) | Active; 2.x uses PEP-621 `[project]` tables | Mandated. Extras: `voice` (heavy audio/ML deps), `dev`. (For the record: uv is the faster tool, but Poetry is the stated requirement and 2.x is current.) |
| Testing | **pytest 8.x** + `pytest-asyncio` + `pytest-qt` + `coverage` | Standard, active | Mandated pytest. `pytest-qt` drives widget tests; fake `ChatProvider`/bus fixtures make agent-loop tests deterministic; target ≥85 % on `core`, `llm`, `agent`, `memory` (GUI and audio excluded from the gate, covered by e2e scripts). |
| Config | **pydantic v2 + pydantic-settings** | Standard, active | Typed, validated settings; env-var secrets; `extra="forbid"` catches typos at startup. |
| Lint/type | **ruff** (lint + format) + **mypy --strict** | Standard, active | One fast toolchain in pre-commit and CI. |

Key sources: [PySide6 on PyPI](https://pypi.org/project/PySide6/) · [Qt for Python 6.10 release notes](https://www.qt.io/blog/qt-for-python-release-6.10-is-here) · [qasync](https://github.com/CabbageDevelopment/qasync) · [faster-whisper](https://github.com/SYSTRAN/faster-whisper) · [ctranslate2 on PyPI](https://pypi.org/project/ctranslate2/) · [chromadb on PyPI](https://pypi.org/project/chromadb/) · [Chroma releases](https://github.com/chroma-core/chroma/releases) · [cartesia on PyPI](https://pypi.org/project/cartesia/) · [cartesia-python releases](https://github.com/cartesia-ai/cartesia-python/releases) · [silero-vad](https://github.com/snakers4/silero-vad) · [openWakeWord](https://github.com/dscripka/openWakeWord) · [Porcupine](https://github.com/Picovoice/porcupine) · [pywinauto](https://github.com/pywinauto/pywinauto) · [Poetry releases](https://python-poetry.org/blog/category/releases/) · [loguru releases](https://github.com/Delgan/loguru/releases) · [google-genai (unified SDK)](https://github.com/googleapis/python-genai) · [google-generativeai deprecation](https://github.com/google-gemini/deprecated-generative-ai-python) · [Gemini migration guide](https://ai.google.dev/gemini-api/docs/migrate)

---

## Appendix A — Security & privacy invariants

- **Local-first**: audio never leaves the machine (wake/VAD/STT local); only final text goes to a cloud LLM, and only when a cloud provider is selected. Memory, transcripts, and embeddings are local files under `data/`.
- **Secrets**: API keys only via environment/`.env` (gitignored); never in YAML, never logged (Loguru filter redacts values of keys matching `*_KEY`, `*_TOKEN`).
- **Tool risk model**: `safe` executes freely; `confirm` blocks on user approval; `dangerous` (shell, file delete, anything irreversible) always confirms and is disabled entirely in "guest" profile. LLM output is untrusted input: tool args are schema-validated before execution, filesystem tools are scoped to configured roots, and no tool composes shell strings from raw model text.
- **Audit**: every tool call and LLM request is persisted (`tool_audit`, `llm_audit`) with correlation ids — behavior is reconstructable after the fact.

## Appendix B — Deferred (explicitly out of v1 scope)

- Out-of-process plugin sandboxing (v1 plugins are trusted, permission-declared).
- Local TTS fallback (text-only degradation instead).
- Multi-process split (audio proc / kernel): the bus contract is designed so selected topics can later cross an IPC boundary without changing publishers/subscribers.
- Mobile/remote clients; REST/WebSocket API surface.
