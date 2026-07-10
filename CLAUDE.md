# Atlas — Project Guide

Atlas is a modular, **local-first** Windows AI assistant (Jarvis-style). Python 3.13, Poetry-managed, package name `assistant`. The full design lives in **ARCHITECTURE.md** (reference spec — module boundaries, event bus contract, memory design, plugin contract, verified library picks). This file is the working summary plus conventions.

## Commands

```powershell
poetry install                 # deps + editable install (needs Python 3.13)
poetry run assistant           # run the service (or: poetry run python -m assistant)
poetry run assistant -p dev    # run with the 'dev' profile (--debug also available)
poetry run assistant chat      # interactive terminal chat (--provider overrides llm.default)
poetry run assistant listen    # push-to-talk voice loop (needs the 'voice' extra + CARTESIA_API_KEY)
poetry run pytest              # tests
poetry run ruff check .        # lint
poetry run ruff format .       # format
poetry run mypy                # strict type check (src/assistant)
python scripts/check_deps.py   # pre-flight: Python 3.13, ffmpeg, git, venv (--strict fails on warns)
```

**Packaging / distribution** (see `README.md`): `scripts/install.ps1` is the one-shot installer (venv + extras + API-key prompt + smoke test). `requirements.txt` (pinned core) and `requirements-full.txt` (pinned all-extras) are exported from the lock for non-Poetry users — regenerate after dep changes with `poetry lock` + `poetry export -f requirements.txt -o requirements.txt --without-hashes` (and `--all-extras` for the full file; needs `poetry-plugin-export`). Dep constraints use standard PEP 508; license is `LicenseRef-Proprietary` + the `Private :: Do Not Upload` classifier.

## Layout (authoritative)

`src/` layout; runtime code under `src/assistant/`. **Where this table and ARCHITECTURE.md §4 disagree on names, this table wins** (ARCHITECTURE.md predates the scaffold: `agent/→brain/+agents/`, `gui/→ui/+desktop/`, `persistence/→database/+models/`).

| Package | Responsibility |
|---|---|
| `core/` | Kernel: event bus, config, logging, errors, composition root. Imports **no** other `assistant.*` package — with one sanctioned exception: `core/container.py` is the composition root and wires every layer by definition. |
| `brain/` | Reasoning core: conversation orchestration, prompt assembly, agentic LLM↔tool loop. |
| `llm/` | Multi-provider LLM abstraction: normalized types, adapters (`anthropic`, `openai`-compatible ×5, `google-genai`), model router. |
| `voice/` | Wake word (openWakeWord), VAD (Silero), STT (faster-whisper), TTS (Cartesia), pipeline. |
| `vision/` | Screen/image understanding. |
| `memory/` | Short-term conversation window + long-term ChromaDB vector memory + consolidation. |
| `agents/` | Specialized task agents built on `brain/`. |
| `plugins/` | Plugin discovery, lifecycle, public plugin API (`manifest.toml`, risk-typed tools). |
| `desktop/` | Windows shell integration: tray, notifications, global hotkeys. |
| `automation/` | Windows control tools (pywin32 primary, PyAutoGUI fallback) — all on one dedicated STA thread; every tool declares `risk: safe\|confirm\|dangerous`. |
| `database/` | SQLite (WAL), migrations, typed repositories. |
| `models/` | Shared domain models / DTOs. |
| `services/` | Long-running background services and scheduled jobs. |
| `ui/` | PySide6 widgets/windows (qasync merged loop; only `ui/` may import PySide6). |
| `utils/` | Small dependency-free helpers. |

Top-level: `config/` (YAML), `tests/`, `docs/`, `assets/`; runtime-only `data/`, `logs/`, `models/` (weights) are gitignored.

## Architecture decisions (summary — details in ARCHITECTURE.md)

- **One event loop**: asyncio, merged with Qt via qasync when the UI arrives. Blocking work leaves the loop (STT worker thread, automation STA thread, `to_thread` for DB/vector queries).
- **Communication rules**: constructor **DI wired only in `core/container.py`** (no DI framework, no service locator); **direct async calls for commands** (one owner, needs an answer); **event bus for facts** (`Event` subclasses, typed pub/sub). Never emulate request/response with paired events.
- **Bus contract** (`core/bus.py`): subscribe by `Event` subclass (subclasses match); per-subscription bounded queue (drop-oldest + warn on saturation); handler errors are isolated and logged; FIFO per subscription only.
- **Config** (`core/config.py`): pydantic-settings; precedence CLI flags > env (`ASSISTANT_*`, nested via `__`) > `.env` > selected profile in `config/config.yaml` > `defaults` > code defaults. Named profiles deep-merge over `defaults`. `extra="forbid"` — typos fail startup loudly.
- **Logging** (`core/logging.py`): Loguru only. Colorized console at configured level; rotating JSON file always at DEBUG; stdlib `logging` intercepted; crash handlers log uncaught exceptions from main thread, threads, and the asyncio loop. Never `print()` in runtime code.
- **Vendor SDK quarantine**: provider SDKs only in `llm/adapters/`; `chromadb` only in `memory/`; `pywin32`/`pyautogui` only in `automation/`; `PySide6` only in `ui/`; audio/STT/TTS libs only in `voice/`.
- **Safety**: every automation/plugin tool declares a risk level; `confirm`/`dangerous` block on user approval; all tool calls and LLM requests get audited to SQLite (Phase ≥2).

## Conventions

- Python 3.13, full type hints, `mypy --strict` clean, `ruff` clean. Google-style docstrings on public APIs.
- Errors derive from `AssistantError` (`core/errors.py`); no silent failures — catch narrowly, log with context, re-raise or degrade explicitly.
- Frozen dataclasses for events; pydantic models for config/validation boundaries.
- Conventional Commits (`feat:`, `fix:`, `chore:` …); feature branches; never commit `.env` or secrets.
- **No TODO stubs**: out-of-scope work is left out entirely, not stubbed.
- Tests live in `tests/` (pytest, `asyncio_mode=auto`); new subsystems ship with tests for their contract (bus semantics, config precedence, etc.). Run coverage with `poetry run pytest --cov=assistant --cov-report=term-missing`.
- **Test-module names must be globally unique** (no `__init__.py` in test dirs → pytest imports by basename): a duplicate `test_foo.py` in two dirs collides. **Shared test helpers do NOT go in `conftest.py`** unless they're fixtures — pytest caches every `conftest.py` under the one module name `conftest`, so `from conftest import X` resolves unpredictably across dirs. Put helper classes/functions in a uniquely named module (e.g. `pipeline_fakes.py`, `spotify_http_fakes.py`) and import that. New plugins need no bespoke test — the parametrized harness (`tests/plugins/harness.py` + `test_plugin_contract.py`) covers the baseline; add specifics only for plugin-specific logic.

## LLM layer rules (`llm/`)

- Callers use `container.llm` (a `ModelRouter`) — never an adapter directly. Provider selection is `llm.default` / `--provider`; providers build **lazily** (unused providers never demand API keys).
- Adapters implement the `LLMProvider` protocol (`generate`, `stream`, tool calling) over normalized types in `llm/types.py`; they translate every vendor exception into `ProviderError` (with `retryable`) and never leak SDK types.
- Adapter types: `anthropic` (Messages API), `gemini` (google-genai unified SDK — never the deprecated `google-generativeai`), `openai_compat` (any OpenAI-compatible endpoint via `base_url`), and the presets `groq` / `ollama` (thin subclasses of `OpenAICompatAdapter` that only preset `_DEFAULT_BASE_URL` / `_DEFAULT_API_KEY_ENV` — zero duplicated wire logic; `ollama` requires no API key). A new preset = subclass + registry entry + `type` Literal; a new wire format = one adapter module + the same two registrations.
- Gemini quirks the adapter hides: function responses are matched by *name* (the adapter recovers names from prior assistant tool_calls by id), function calls may lack ids (synthesized as `{name}-{index}`), and `finishReason` is STOP even for tool requests (normalized to `tool_calls`).
- The router publishes `LLMRequestCompleted` / `LLMRequestFailed` on the bus for every request.
- Adapter tests mock HTTP with `httpx.MockTransport` injected into the real SDK clients (`max_retries=0`) — never call real APIs in the suite.

## Persistence & memory rules (`database/`, `memory/`)

- SQLite at `data/assistant.db` (WAL, foreign keys on). Migrations are ordered scripts in `database/migrations.py`; `PRAGMA user_version` tracks the version — **append new scripts, never edit shipped ones**. The engine refuses databases newer than the build.
- All SQL lives in `database/repositories.py` (`SessionRepository`, `MessageRepository`, `ProfileRepository`); callers use the domain records in `models/conversation.py`.
- Short-term memory (`memory/short_term.py`): every turn persists immediately; the in-window turns are budgeted by *estimated* tokens (`memory/tokens.py`, ~4 chars/token heuristic). On overflow, oldest turns fold into a rolling summary and `sessions.summary_through_seq` advances — **compaction never deletes rows**; resume loads only the un-summarized tail plus the summary.
- Summarization uses the LLM (`memory/summarizer.py`) when `memory.summarize_on_overflow` is true and must always degrade to plain fallback notes on failure — compaction can never stall a conversation.
- `assistant chat` resumes the latest session by default; `--new` (or `/new` in-REPL) starts fresh; the first user message becomes the session title.
- DB tests run against a `tmp_path` SQLite file with the engine closed in the fixture — never against `data/assistant.db`.

## Long-term memory rules (`memory/long_term.py`, ChromaDB)

- Vector store: Chroma `PersistentClient` at `data/chroma`, cosine space, collection `memories`. **We always supply vectors** via the injected `EmbeddingProvider` (`memory/embeddings.py`) — Chroma never embeds. Default provider: local ONNX MiniLM (`all-MiniLM-L6-v2`, 384-dim, downloads once to `~/.cache/chroma`). Swapping the embedding model invalidates the store — delete `data/chroma` and let consolidation rebuild.
- Items are typed (`fact|preference|project|task|goal`) with importance 0..1 (assigned by the extractor LLM, clamped). Near-duplicate stores (similarity ≥ `dedupe_similarity`) update the existing item (max importance) instead of accumulating clones.
- Recall ranks by `0.6·similarity + 0.25·recency + 0.15·importance`, filters below `min_similarity`, and bumps access stats on winners. The chat loop injects recalled items as a system block **before every LLM call**; recall failures degrade to no recall, never block a turn.
- Consolidation (`memory/consolidator.py`) condenses idle, never-consolidated sessions into items via the LLM (strict JSON array; malformed elements skipped, non-array replies retried later). Runs as a background task at chat start (with the active session excluded), followed by `decay()`, which deletes items whose importance halves every `half_life_days` since last access and lands below `prune_below`.
- **Chroma's lazy open must stay serialized** (`asyncio.Lock` in `_ensure_open`): concurrent `PersistentClient` creations for one path corrupt its process-wide system registry. `aclose()` clears Chroma's system cache so the same path can reopen in-process (tests rely on this).
- Long-term tests use the deterministic `FakeEmbeddings` from `tests/memory/conftest.py` (bag-of-words vectors) — never download the real model in the suite.

## Plugin rules (`plugins/`)

- A plugin is a class satisfying the `Plugin` protocol (`plugins/api.py`): `PluginMetadata` (name/description/permissions/risk), a JSON-Schema `parameters` object, `async execute(arguments) -> str`. New plugins: copy `PLUGIN_TEMPLATE.py` (repo root) into `plugins/builtin/<name>.py` with a module-scope `create_plugin(services)` — the loader auto-discovers; **there is no registration list**.
- Expected failures are *returned* as `"ERROR: ..."` strings (the model reacts to them); raising is for bugs — the registry catches, logs, publishes `PluginExecutionFailed`, and returns an ERROR result. Every call is bounded by `plugins.execute_timeout_seconds`.
- Dispatch is a **direct** `registry.execute()` call (tool calls need answers; the bus contract forbids request/response emulation) — the bus carries the fact stream: `PluginExecutionStarted/Completed/Failed` for every call, which is what the audit trail consumes.
- The chat REPL runs tool rounds (`plugins.max_tool_rounds` cap, then tools are withheld to force a text answer); all tool-call and tool-result messages persist through short-term memory, and a `ProviderError` rolls the *entire* turn back.
- Plugins never write raw SQL (notes → `NotesRepository`, migration v3) and publish user-facing async notifications as bus events (timer → `TimerFired`, printed by the REPL).
- `risk="confirm"/"dangerous"` is recorded on events today; blocking on user approval arrives with the confirmation gate (brain phase).

## Security rules (`security/`) — fail closed, always

- **Permission policy** (`policy.py`): plugins declare `permissions`; the active profile's `security.permissions.allow`/`block` globs decide usability. **Block always wins**; every declared permission must pass. Enforced at the registry twice — blocked plugins aren't advertised as tools *and* a call that arrives anyway is refused.
- **Confirmation** (`confirm.py`): `confirm`/`dangerous` risk pauses for a `ConfirmationProvider`. No provider, a timeout (`security.confirm_timeout_seconds`), or a raising provider **all deny** — dangerous actions never run un-approved. The console provides `ConsoleConfirmer` (y/n); GUI later.
- **Secrets** (`secrets.py`): OS keyring preferred, Fernet-encrypted file fallback (`data/secrets/`). Nothing sensitive in plaintext. Provider keys resolve env/`.env` first, then the store (`resolve_api_key`); manage with `assistant secrets set|list|delete`. `secrets set` reads a hidden prompt (needs a real terminal — won't accept piped stdin).
- **Audit** (`audit.py`): append-only `data/audit.jsonl`, one JSON object per *attempted* action (actor, event, action, redacted params, decision, outcome, confirmed_by, duration). Sensitive param keys are redacted; audit-write failure logs loudly but never blocks the action.
- The registry is the single enforcement chokepoint: policy → confirmation → timeout/exception isolation, every attempt audited. `data/` (secrets, audit, db, chroma) is gitignored.

## Automation rules (`automation/`)

- The **only** package that may import OS backends (`pywin32`, `pyautogui`, `pyperclip`, `pycaw`, `mss`, `opencv-python`, `windows-toasts`, `screen-brightness-control`). They're an optional extra (`poetry install --extras automation`), lazy-imported inside `system_ops`, so the base app imports and unit-tests without them; a missing backend surfaces as `AutomationError(kind="backend_missing")` at call time.
- **All blocking OS/COM work runs on one dedicated STA thread** (`executor.SystemExecutor`, a lazy daemon singleton via `get_system_executor()`; the container calls `shutdown_system_executor()`). Plugins `await runner.run(lambda: system_ops.foo(...))`. Never call an OS backend off this thread — COM needs the apartment and serialization prevents interleaved input.
- Every OS call lives behind `system_ops` (one-shot) or `recording.ScreenRecorder` (stateful) and raises categorized `AutomationError` (`not_found`/`permission_denied`/`backend_missing`/`unsupported`/`invalid_input`/`backend_error`) — never a raw `pywintypes.error`.
- The 8 automation plugins live in `plugins/builtin/` (thin, auto-discovered), share `_automation_base.AutomationPlugin` (funnels `AutomationError` → `"ERROR: ..."`), are all `risk="safe"` (this phase is the no-confirmation tier), and declare granular `system.*` permissions (`system.apps|windows|input|clipboard|audio|display|notify|screen|web`) so the `restricted` profile (`block: ["system*"]`) locks them all down. Every call is audited by the Phase-6 registry.
- Tests mock `system_ops` functions (monkeypatch the module) and use `InlineRunner` — never touch a real backend.

## High-risk automation (confirmation-gated)

- **Per-action risk**: the registry resolves each call's risk via an optional `risk_for(arguments) -> Risk` on the plugin (falls back to `metadata.risk`). **Fail-closed**: a raising or invalid `risk_for` is treated as `dangerous`. Mixed-risk plugins set `metadata.risk="dangerous"` as the safe default and narrow per action.
- Plugins (all in `plugins/builtin/`, ops facades in `automation/*_ops.py` / `shell.py`, mostly stdlib `subprocess` so no extra deps): `file_ops` (search=safe, move/copy/rename/mkdir/open=confirm, **delete=dangerous, always**), `processes` (list/focus=safe, **kill=dangerous**), `power` (lock/sleep=confirm, restart/shutdown=dangerous, **cancel=safe**), `shell` (**always dangerous**). Permissions `system.files|process|power|shell` → `restricted` profile blocks all.
- **File guard**: `file_ops._guard_destructive` refuses drive roots and the Windows dir for delete/move/rename/copy — a second barrier beneath confirmation.
- **Shell policy**: `shell.classify_command` — a command runs without `allow_unlisted=true` only if its base is on `automation.shell.allowlist` AND it has no control operators (chaining/redirection/substitution). Every command confirms and is logged in full (`logger.info` + audit) — never put secrets in shell args.
- **Power countdown**: restart/shutdown use Windows' native cancellable `shutdown /t N`; `power cancel` runs `shutdown /a`.
- Confirmation gating has dedicated tests (`tests/plugins/test_confirmation_gating.py`) proving each high-risk action never executes without approval and each safe action does — through the real registry with mocked ops.

## Vision (`vision/`)

- Scoped to text extraction + a "describe my screen" flow. **Icon/button detection and chart/layout understanding are a deliberate later follow-up — not started.**
- **OCR = RapidOCR** (ONNX Runtime), behind a swappable `OcrEngine` protocol (`vision/ocr.py`). Chosen over PaddleOCR/EasyOCR: runs PaddleOCR's PP-OCR models via ONNX Runtime with **no PaddlePaddle/PyTorch** (the exact Windows/3.13 install pain those hit), actively maintained (July 2026, PP-OCRv5/v6), and ONNX Runtime is already in the tree via ChromaDB. `_lines_from_result` tolerates both the 2.x `.txts` object and the old tuple API.
- Region picker: `vision/region.py`, **tkinter (stdlib, no dep)** — full-screen overlay, drag to select, Esc cancels; runs via `asyncio.to_thread`. `normalize_region` is the pure, tested part.
- Screenshot bytes come from `automation.system_ops.capture_screenshot_bytes` (keeps `mss` quarantined in `automation/`) on the STA executor.
- "Describe my screen" (`vision/describe.py`): screenshot + OCR text → vision model via the Phase-2 provider layer. **The LLM adapters were extended for images**: `ChatMessage.images: tuple[ImageContent,...]` (user messages only); Anthropic base64 blocks, OpenAI `image_url` data URIs, Gemini `Part.from_bytes`. OCR text is always in the prompt so even a text-only provider gives an OCR-grounded answer; set `vision.provider` to a vision-capable provider if `llm.default` is text-only.
- PDF: `vision/pdf.py` via pypdf — embedded text layer only; scanned/image-only PDFs report "no text layer" (PDF-page OCR is the later follow-up).
- Plugins: `vision` (describe/ocr, perm `system.screen`) and `pdf` (perm `system.files`), both safe-tier. `PluginServices` now carries `llm` (the router) for plugins that call models. Backends are the `vision` extra (`poetry install --extras vision`); lazy-imported, missing → `AutomationError(backend_missing)`.

## Voice (`voice/`)

- Basic **non-streaming push-to-talk** loop (`assistant listen`). Hold a hotkey → record → transcribe (local Whisper) → chat pipeline → Cartesia TTS → play. Wake words and streaming are the deliberate next step.
- **STT = faster-whisper** (CTranslate2), local/offline, int8 CPU by default; model loads once at startup. `WhisperTranscriber.transcribe(np_float32_16k)` off the loop.
- **Mic/speaker = sounddevice**; **hotkey = pynput** (global press/release, auto-repeat debounced, thread-hops to the loop via `call_soon_threadsafe`). `resolve_key_spec` is the pure/tested part.
- **TTS = Cartesia** non-streaming: `client.tts.bytes(model_id, transcript, voice_id, output_format=raw pcm_f32le)` → `np.frombuffer` → `sd.play`. Key via `resolve_api_key(CARTESIA_API_KEY)` (env → secret store, same path as LLM keys).
- **`VoiceLoop`** (`voice/pipeline.py`) is the state machine: `idle→recording→processing→idle`; presses during processing are ignored; every failure (VoiceError/ProviderError/unexpected) is caught, reported, and returns to idle. All backends are injected, so the loop is fully unit-tested without hardware.
- **`Conversation`** (`brain/conversation.py`) is the reusable **non-streaming** Phases-2-4 turn processor (session + short-term memory + long-term recall + `router.generate` + persist + rollback-on-ProviderError + first-message titling). Voice uses it; the console still streams/does tool rounds itself. Shared `recall_context` now lives in `memory/recall.py` (console adopted it).
- Backends are the `voice` extra (`poetry install --extras voice`: faster-whisper, sounddevice, pynput, cartesia); lazy-imported, missing → `VoiceError(backend_missing)` with an install hint. Voice replies use a spoken-style system prompt (short, no markdown).
- **Streaming mode (`voice.mode: streaming`, default)**: hands-free wake word → VAD endpoint → partial transcripts → streaming TTS with barge-in. `run_voice_session` dispatches on mode and **auto-falls back to `run_simple_session`** on any `VoiceError` at init.
  - Capture = **RealtimeSTT** (`streaming_stt.py`, `SpeechListener` iface): wake word + Silero/WebRTC VAD + faster-whisper partials. **Default engine = OpenWakeWord (no key)** — ships "jarvis" (hey_jarvis); `active_wake_words` maps friendly→model and marks the rest inactive. `pvporcupine` is the optional low-idle-CPU engine (built-ins jarvis/computer, needs free `PICOVOICE_ACCESS_KEY`); engine-branched in `RealtimeSttListener.start()`.
  - Streaming TTS = **Cartesia SSE** (`streaming_tts.py`): `tts.sse(...)` yields base64 pcm chunks; `out.abort()` + `_WRITE_BLOCK` sub-block stop = ~immediate barge-in. Prosody via `build_prosody`: top-level `speed` (slow/normal/fast, sonic-2) + `generation_config` `emotion`/`volume` (**sonic-3+ only**). When AEC barge-in is active it plays at the **16 kHz mic rate** so the far-end reference is sample-accurate (slight fidelity trade for better cancellation); `barge_in: false` plays at full `tts_sample_rate`.
  - **AEC (`aec.py`, `EchoCanceller`)**: WebRTC APM/AEC3 via `aec-audio-processing` (only lib with a Windows/3.13 wheel; webrtc-audio-processing + speexdsp are source-only). 10 ms/160-sample int16 frames: `process_reference(far)` then `process_capture(near)->cleaned`. Speaker taps the exact output frames into a `ReferenceTap` (FIFO); `barge_in.py` `BargeInMonitor` runs AEC then **webrtcvad on the *cleaned* signal** (never raw mic) → `SpeechGate` → stop. **No AEC backend → `EchoCanceller` raises `VoiceError` → session disables barge-in (= `barge_in: false`) with a clear log, never crashes.** Full-duplex still needs a live speaker+mic check; `aec_stream_delay_ms` may need per-machine tuning.
  - Streaming deps = **`voice-streaming` extra** (realtimestt→torch CPU, openwakeword, webrtcvad-wheels, aec-audio-processing); lazy-imported.

## Web capabilities (`web/`) + plugins

- **`web/` capability layer**: each capability is a thin client with its network call isolated (mockable) and failures wrapped in `WebError(kind=...)`; backends are **lazy-imported**, so the web plugins register even without the `web` extra and fail gracefully at call time. Shared async HTTP in `web/http.py`.
- **Keyless data sources**: search/news = DuckDuckGo (`ddgs`, rate-limited → graceful); Wikipedia REST/action API; weather = Open-Meteo (geocode + current); stocks = **Yahoo Finance chart API** (Stooq 404'd); crypto = CoinGecko; YouTube search = `yt-dlp` flat extraction.
- **Plugins** (`plugins/builtin/`, all permission `network`, safe-tier unless noted): `web_search` (search|news), `wikipedia`, `weather`, `finance` (stock|crypto), `youtube`, `download`, `browser`. All extend `_web_base.WebPlugin` (funnels `WebError` → `"ERROR: ..."`).
  - **`download`**: `risk_for` = safe inside `web.downloads_dir`, else **confirm** (Phase-6 gate); `metadata.risk="dangerous"` fail-closed default.
  - **`browser`** (Playwright, `web/browser.py` `BrowserService`): headless Chromium in a fresh logged-out context, single reused page, actions navigate/read/click/type; needs `playwright install chromium`; cleaned up via the plugin's `aclose` (registry calls optional per-plugin aclose).
- **Research mode** (`web/research.py` `ResearchEngine`): search → read top results (trafilatura + fallback) → LLM synthesis with inline `[n]` citations + a Sources list. The **Research agent now uses it** (built in `build_pipeline`), degrading to a model-knowledge answer on `WebError`.
- `web` extra: ddgs, trafilatura, yt-dlp, playwright, httpx. Config: `web` section.

## Productivity (`productivity/` + plugins)

- **Persisted in the Phase-3 DB** (migration v3→4: `calendar_events`, `todos`, `scheduled_events`, `clipboard_history`). `productivity/store.py` holds the repositories; `productivity/models.py` the dataclasses; `productivity/timeparse.py` pure time parsing.
- **Plugins** (`plugins/builtin/`, all safe-tier): `calendar` (local-first; docstring marks the Google Calendar hook — sync against `CalendarRepository`, **not built**), `todo`, `reminders` (one-off at ISO datetime / +N min), `alarms` (time-of-day, optional daily), `pomodoro` (in-memory cycles), `clipboard_history` (searchable rolling buffer, opt-in `watch` auto-capture). Non-LLM ones extend **`_tool_base.ToolPlugin`** (ValueError→"ERROR:"). The existing `timer` plugin (in-memory countdowns) covers timers.
- **Reminders/alarms scheduler** (`productivity/scheduler.py`): a **process-wide singleton** (`get_scheduler`) shared by both plugins — arms an asyncio task per event, re-arms pending on startup, fires past-due-while-offline promptly, daily alarms roll over, publishes `ScheduledFired`. Container calls `shutdown_scheduler()` in aclose.
- **Thin LLM plugins** (`_llm_base.LlmPlugin`, well-built prompts over `services.llm`): `translate`, `writing_assistant`, `summarize`, `email_draft`, `meeting_notes`.
- Each plugin has its own test file; plus `productivity/` domain tests (store, scheduler, timeparse). Shared `FakeRouter` in `tests/plugins/conftest.py`.

## Integrations (`plugins/<service>/`)

- **Loader now discovers integration packages** directly under `plugins/` (not just `plugins/builtin/*.py`): any subpackage of `assistant.plugins` (except `builtin`) whose `__init__` re-exports `create_plugin` is auto-registered. Same `Plugin` protocol.
- **Spotify** (`plugins/spotify/`, official Spotify **Web API** over httpx — no SDK): actions `play`/`pause`/`next`/`play_track` (search-and-play). Permissions `network` + `spotify` tag; safe-tier. `SpotifyError` maps statuses → **premium_required (403)**, **no_device (404)**, not_found, network.
  - **Auth = OAuth 2.0 Auth-Code** (`auth.py`, scopes `user-modify-playback-state`, `user-read-playback-state`). **`assistant spotify-login`** (`login.py`) runs a one-shot loopback flow → stores the **refresh token in Phase-6 secret storage**; client refreshes the access token + retries once on 401. Creds/refresh resolve via `resolve_api_key`. Not connected → clear "run spotify-login" message.
  - **Requires Spotify Premium + an active device** (playback endpoints 403/404 otherwise) and a user-registered OAuth app. Config `integrations.spotify` (redirect_uri, market, secret key names); `spotify` extra (httpx). Tests mock the API (no network).
- **Google Calendar** (`plugins/google_calendar/`, official Calendar API v3 over httpx): actions `agenda` (list upcoming), `create` (add event), `sync` (import upcoming Google events into the local `CalendarRepository` — **the hook the local `calendar` plugin documented**; deduped by title+start, idempotent). Perms `network` + `google_calendar`; safe-tier. `GoogleCalendarError` → permission_denied (403), not_found (404), network.
  - **Auth = OAuth 2.0 Auth-Code** (`auth.py`, scope `calendar.events`, `access_type=offline` + `prompt=consent` for a refresh token). **`assistant gcal-login`** loopback flow → refresh token in secret storage; client refreshes + retries on 401. **Gotcha: in OAuth "Testing" mode the refresh token expires after 7 days** (publish the app for durable access); the `calendar.events` scope is "sensitive" (unverified-app warning). Config `integrations.google_calendar`; `google-calendar` extra (httpx).
  - **Both integration `login.py` files share a near-identical loopback pattern**; if a third appears, factor a shared `oauth_loopback` helper.

## Agent layer (`agents/`)

- Event-driven multi-agent pipeline; **agents talk ONLY over the Phase-1 bus — no agent imports another agent** (they may import shared capabilities: router, registry, long_term). Composition root is `pipeline.build_pipeline(container, provider)`.
- **Turn flow**: `UtteranceReceived` → Coordinator classifies → `IntentClassified` + `TaskDispatched(agent=X)` → specialist runs → `TaskCompleted` → `TurnCompleted`. Events in `agents/events.py`; correlation via `base.Awaiter` (id-keyed futures + `asyncio.wait_for` timeouts, since publish is fire-and-forget).
- **`base.py`**: `Agent` (bus lifecycle), `SpecialistAgent` (handles `TaskDispatched` addressed to it, isolates exceptions into a failed `TaskCompleted`, replies). `new_id()`.
- **Agents**: `coordinator` (classify → dispatch one top-level task → await → `TurnCompleted`; `LLMClassifier` with injectable `Classifier` protocol + `AGENT_CATALOG`, robust JSON parse + fallback to `execution`); `execution` (merged Tool+Execution — LLM tool loop over the safety-gated registry); `research` (**stub till Phase 15** — LLM answer, says it can't fetch live data); `vision` (delegates to the `vision` plugin via registry); `memory` (recall/store on `LongTermMemory`, heuristic store-vs-recall); `reasoning` (multi-step: `Planner` → dispatches sub-tasks to specialists over the bus → collects → synthesizes; itself a specialist); `voice` (thin I/O state tracker: idle/listening/processing/speaking/interrupted).
- **`AgentPipeline.run(utterance)->str`** is the drop-in replacement for the single-LLM turn. `assistant chat` uses it by default; **`assistant chat --simple`** keeps the Phase-10 single-LLM streaming loop (`run_console_chat`) for debugging. Agent REPL = `ui/agent_console.py`.
- **Conversational continuity** (`agents/history.py`): the pipeline records each turn into a shared `TurnHistory` (rolling 6-turn window, entries clipped); `LLMClassifier` routes follow-ups with the transcript in its prompt, and the coordinator passes it to specialists via `TaskDispatched.context[CONTEXT_KEY]` (bus-only rule intact). Execution + research-fallback append it to their system prompts. In-memory/session-scoped; the research *engine* still searches the literal query (follow-up query rewriting = future step).

## Desktop shell (`desktop/` + `ui/`)

- **PySide6 glass UI** launched by `assistant desktop` (needs the `desktop` extra: PySide6 + qasync). Qt and asyncio run together via **qasync** (`QEventLoop`), so bus handlers run on the Qt thread and safely re-emit as Qt signals.
- **`desktop/app.py`** `run_desktop()` = the composition root: container → `build_pipeline` → `UiBridge` → bubble/window/controller. **Risky tool calls pause on the GUI approval dialog** (`ui/widgets/confirm_dialog.py`): `QtConfirmer` implements the Phase-6 `ConfirmationProvider` — an always-on-top glass card (risk badge, argument preview, Allow/Deny) resolving an asyncio future from its buttons (qasync = one loop). Fail-closed: Deny is the default button, Esc/close deny, and the registry's `confirm_timeout` cancels the coroutine (dialog torn down, action denied). Requests serialize via an asyncio.Lock. Tests drive the real registry through the dialog.
- **`desktop/bridge.py`** `UiBridge(QObject)`: subscribes to `IntentClassified`/`VoiceStateChanged` → Qt signals; `send(text)` drives `pipeline.run` and publishes processing/idle so the visualizer animates during a turn.
- **`desktop/view_state.py`** (pure `ViewStateMachine`: bubble/expanding/expanded/collapsing) + **`view_controller.py`** (parallel geometry+opacity `QPropertyAnimation` — the window grows out of the bubble and shrinks back).
- **`ui/theme.py`**: soft glassmorphism palette + QSS + layered soft shadow. **`ui/widgets/glass.py`** `GlassWindow`: frameless translucent rounded base + optional Windows acrylic blur (DWM via ctypes, graceful no-op). **`bubble.py`** (always-on-top orb, click/drag/right-click-quit), **chat.py`/`chat_window.py`** (transcript + composer + header), **visualizer.py`** + pure **levels.py`** (`bar_levels(state, phase)` → mic/visualizer driven by live I/O state).
- The **StreamingVoiceLoop optionally publishes `VoiceStateChanged`** on the bus (`bus=container.bus`), so the real Phase-11 voice pipeline's state drives the same visualizer.
- **Tests run offscreen** (`QT_QPA_PLATFORM=offscreen`, pytest-qt `qtbot`); pure logic (view-state, levels) tests need no display. Verified by rendering widgets to PNG.
- **Home hero (Phase 22, matches mood board)**: `ui/widgets/hero.py` — **full-bleed atmospheric background** (soft lavender/pink gradient + radial bloom, painted at the *window* level behind sidebar+content on Home only via `AtlasWindow.paintEvent` + `_home_active`, no seam; optional `assets/backgrounds/home.(jpg|png)`), the **orb as large centered hero** (210px), a **personalized time-aware greeting** ("Good morning/…, <real OS user>"), an **action row** (Write/Analyze/Organize/Create/Plan/Automate — each primes the search bar → real pipeline), and **floating Focus + Today cards** (real Pomodoro status / real calendar with honest empty states, never fake events). Chat is a **floating "Conversation" panel** (`hero.ConversationPanel`) revealed on first message (hides the shortcuts), not appended below. The old stat-card grid was removed.
- **Routing text is not user-facing**: `ChatView.set_route` logs "routed to X" at DEBUG (→ Logs viewer) and only shows the in-chat badge when `set_debug_routing(True)`.
- **Atlas reskin (Phase 20)**: **light theme is primary** (`ui/theme.py` `Palette` dataclass: Frosted White #F7F7F8 / Cream #FAF4F2 / Soft Pink #F6E6E4 / Charcoal #0F0F12 / Rose Gold #EBC1C6 / Silver #D6D6DA); **DARK preserved as a toggle** (`set_theme`/`toggle_theme` mirror onto module tokens the painted widgets read, so a switch restyles the live tree). Inter font stack (SIL OFL) → Segoe UI Variable fallback; `load_fonts()` picks up `assets/fonts/Inter-*.ttf` if bundled. **Native backdrop** (`glass.py`): Mica (Win11 22H2+, build ≥ 22621) → Acrylic (Win10 1803+) → painted panel; `backdrop_mode()` pure/tested; `GlassWindow(tool=False)` for the main frame. **`ui/widgets/atlas_window.py` `AtlasWindow`** = the new shell: top **search bar** ("Ask Atlas anything…") → pipeline, left **sidebar** (Home/Focus/Calendar/Apps/Settings, `sidebar.py`), custom **Windows window controls** (min/max/close right-aligned, `titlebar.py`), **cards** (`cards.py` + `desktop/home_data.py` real data only; `coming_soon()` placeholder for unbacked), **notification center** (`notifications.py`, fed by real `ScheduledFired`/`TimerFired`/`PomodoroPhaseChanged` via the bridge), **Ctrl+K command palette** (`command_palette.py`). Pages: Home=chat+cards, Focus=Pomodoro (real plugin), Calendar=local events (+Google sync note), Apps=open-by-name (real)+coming-soon grid, Settings=embedded admin tabs. Bubble kept as launcher (orb work deferred).
- **Admin screens** (`ui/widgets/admin.py`, opened via Settings sidebar item → embedded tabs, or `AdminWindow`): Dashboard (provider/model, memory + session counts, plugin count, recent audit), Settings (profile switcher, default-provider picker, per-provider model fields, API-key entry → **encrypted secret store**), Plugins (permissions + risk + enable/disable), Memory (browse/search short- & long-term, per-row delete), Logs (live-tail app log + audit log). One `desktop/admin_data.py::AdminData` service backs them all; screens have sync `populate(...)` (testable) + async `refresh()`. Config edits go through **`core/config_editor.py` (ruamel, comment-preserving)** and apply on restart; secrets/memory-deletes apply immediately. Utils: `desktop/log_tail.py` (`LogTailer` incremental), `desktop/audit_read.py`. Backend adds: `LongTermMemory.list_all/delete`, `SessionRepository.list_recent`.

## Atlas Core orb (`ui/orb/`)

- **State-driven looping video + glow fallback**, tied to the Phase-11 voice pipeline. **Pure/tested logic**: `state.py` `map_voice_state` (`processing`→`thinking`, `interrupted`→`listening`) + `CrossfadeController` (timed blend `(from, to, t)`, never jump-cuts); `audio.py` `rms` + `AmplitudeEnvelope` (fast attack/slow release); `glow.py` seamless sum-of-sines pulse + `ring_radii` (speaking driven by live amplitude).
- **`orb_widget.py OrbWidget`** composites outgoing-over-incoming at the crossfade opacity each frame (~60fps). Video via `video.py` (QMediaPlayer→QVideoSink, muted, `Loops.Infinite`) loaded from **`assets/orb/{idle,listening,thinking,speaking}.mp4`** (don't exist yet — user supplies); each missing state falls back independently to the **procedural radial-gradient glow** (demoable now, no blank/crash). `set_voice_state()` / `set_amplitude()`.
- **Speaking ring = live, not baked**: painter ring in `orb_widget` (default, reacts to `set_amplitude`) + a **QML shader** (`assets/orb/OrbRing.qml` + `orb_ring.frag`, compile with `qsb`→`.qsb`; Canvas fallback if uncompiled) hostable via `ring_quick.py` QQuickWidget.
- Wired into `AtlasWindow` Home (replaces the bar visualizer), driven by `bridge.voiceStateChanged`; `AtlasWindow.set_amplitude()` forwards TTS level (real-audio tap is a live-check step). Tests cover the logic only (visual = live check).

## Phase status

- **Phase 0 (done)**: Poetry project, package skeleton, config system with profiles, Loguru + crash handlers, typed event bus, composition root, `python -m assistant` entry point with banner and clean Ctrl+C shutdown, smoke tests.
- **Phase 1 LLM layer (done)**: `LLMProvider` protocol + normalized types, Anthropic + Gemini + OpenAI-compatible adapters with tool calling, config-driven `ModelRouter` with bus telemetry, `assistant chat` streaming REPL, mocked-HTTP adapter tests + router tests.
- **Phase 3 persistence (done)**: SQLite engine + versioned migrations, typed async repositories (sessions/messages/profile), token-budgeted short-term memory with rolling summarization, chat loop persists + resumes across restarts.
- **Phase 4 long-term memory (done)**: ChromaDB vector store behind a swappable embeddings interface (local ONNX default), LLM consolidation of idle sessions into typed importance-scored items, recall-before-every-call, decay/pruning, full round-trip tests.
- **Phase 5 plugins (done)**: Plugin protocol + registry + auto-discovery loader, tool-call routing with timeout/error isolation and bus events, calculator/timer/notes reference plugins, chat tool rounds, PLUGIN_TEMPLATE.py.
- **Phase 6 safety layer (done)**: permission policy (allow/block globs, block-wins, per-profile), confirmation flow (fail-closed CLI y/n), encrypted secret storage (keyring + Fernet file fallback, `assistant secrets`), append-only JSON audit log. Enforced at the registry chokepoint; three required proofs green.
- **Phase 7 automation (done)**: `automation/` STA executor + lazy OS facade + screen recorder; 8 plugins (apps, windows, input, clipboard, media, notify, screen, open_url) covering app/window/input/clipboard/volume/brightness/notification/screenshot+recording/URL. Granular `system.*` permissions, all safe-tier + audited. Mocked-OS tests; live-verified read-only ops through the real STA thread.
- **Phase 8 high-risk automation (done)**: per-action `risk_for` in the registry (fail-closed); file_ops/processes/power/shell plugins gated through Phase-6 confirmation; delete/kill/restart/shutdown always confirm; shell allow-list + `allow_unlisted` opt-in + full-command logging; file destructive-path guard; power native cancellable countdown. Confirmation-gating tests; live-verified through the real registry (delete blocked without approval, `format C:` refused post-approval, shutdown blocked).
- **Phase 9 vision (done)**: RapidOCR (ONNX) behind a swappable engine, tkinter region picker, PDF text (pypdf), "describe my screen" via image-extended LLM adapters; `vision`/`pdf` plugins. Live-verified: real OCR, screenshot→OCR, PDF extract, image+OCR reaching the provider layer.
- **Phase 10 voice (done)**: non-streaming push-to-talk `assistant listen` — faster-whisper STT, sounddevice mic/speaker, pynput hotkey, Cartesia TTS; reusable `Conversation` turn processor (Phases 2-4). Live-verified: real Whisper transcribed SAPI speech 5/5 words, real VoiceLoop ran end-to-end. `assistant mic-test` diagnostic. STT default device = cpu.
- **Phase 11 streaming voice (done)**: wake word + VAD + partial STT (RealtimeSTT) → streaming Cartesia SSE TTS with barge-in + prosody (speed/emotion); simple mode kept as auto-fallback. Live-verified: real SSE streaming, prosody (fast shorter), mid-stream interruption + abort, RealtimeSTT init, graceful no-key fallback.
- **Phase 11b (done)**: default wake engine → **OpenWakeWord (keyless, "jarvis")**, Porcupine kept optional; **AEC** (WebRTC AEC3 via aec-audio-processing) fixes barge-in self-interruption — reference-tap from speaker + VAD on cleaned signal; graceful disable if no AEC backend. Live: keyless jarvis loads, **46.9 dB** synthetic echo suppression. Full-duplex speaker+mic still needs a manual live check.
- **Phase 12 agent layer (done)**: bus-only multi-agent pipeline — Coordinator routes to Execution/Research(stub)/Vision/Memory/Reasoning specialists + thin Voice state agent; `assistant chat` uses it, `--simple` keeps the single-LLM loop. Live: real Groq LLM routed 6/6 intents; end-to-end turn answered. Research real impl = Phase 15.
- **Phase 13 desktop shell (done)**: PySide6 glass UI (`assistant desktop`) — floating bubble, chat window wired to the agent pipeline, state-driven voice visualizer/mic, smooth bubble↔window animation; qasync bridges Qt+asyncio.
- **Phase 14 admin screens (done)**: Settings/Plugins/Memory/Logs/Dashboard in a tabbed AdminWindow (gear button), backed by `AdminData`; API keys → encrypted secret store, config edits via comment-preserving ruamel. Offscreen-render + real-container reads verified. Default LLM provider fixed to groq (no anthropic key) + Execution agent degrades gracefully on flaky tool-calling.
- **Phase 15 web plugins (done)**: search/news/wiki, weather, stocks/crypto, YouTube, downloads (confirm-gated outside the downloads folder), Playwright browser automation, and research mode (cited synthesis) wired into the Research agent. All keyless; live-verified against real services.
- **Phase 16 productivity plugins (done)**: calendar (local-first + Google hook noted), todo, reminders, alarms, pomodoro, clipboard history, and thin LLM tools (translate/writing/summarize/email/meeting-notes); all DB-persisted where relevant. Live-verified.
- **Phase 17 Spotify integration (done)**: playback plugin (play/pause/next/search-and-play) over the official Web API; OAuth via `assistant spotify-login` with the refresh token in secret storage; loader extended to discover `plugins/<service>/` packages. Requires Premium + active device.
- **Phase 18 Google Calendar integration (done)**: agenda/create/sync (sync imports into the local `CalendarRepository`); OAuth via `assistant gcal-login`, refresh token in secret storage. Fulfils the Phase-16 calendar hook.
- **Phase 19 QA/testing pass (done)**: `pytest-cov` (coverage **76%**, `--cov-fail-under=70`); real gaps filled (web http/search/youtube/download backends, agents/memory, summarizer, loader branches, login guards). **End-to-end integration tests** (`tests/integration/`, all I/O mocked): text→routing→plugin→response and voice→transcription→response→TTS. **Shared plugin harness** (`tests/plugins/harness.py`) + a parametrized contract test over every discovered plugin (new plugins tested for free). **GitHub Actions** (`.github/workflows/ci.yml`): ruff + mypy + pytest --cov on push/PR (windows-latest, py3.13, `desktop` extra). 555 tests.
- **Phase 20 Atlas UI reskin (done)**: light-primary/dark-secondary theme, native Mica/Acrylic backdrop, new shell (search bar, sidebar, real-data cards, notification center, Ctrl+K palette, Windows window controls).
- **Phase 21 Atlas Core orb (done)**: state-driven looping-video system (crossfade per voice state) with a procedural glow fallback until `assets/orb/*.mp4` exist, and a live audio-reactive speaking ring (painter + QML shader). Wired to the voice pipeline state; logic unit-tested.
- **Phase 22 Home hero rebuild (done)**: recomposed Home to the mood board — full-bleed atmosphere, large centered orb hero, personalized greeting, action shortcut row, floating Focus/Today cards (real data only), intentional conversation panel; routing text moved out of the chat to the log. Live-verified.
- **Phase 23 GUI confirmation dialog (done)**: `QtConfirmer` + `ConfirmDialog` — risky tool calls in the desktop app pause on an always-on-top approval card; Allow executes, Deny/Esc/close/timeout deny (fail-closed preserved). Proven through the real registry in tests.
- **Phase 24 conversational continuity (done)**: rolling `TurnHistory` through classifier + dispatch context; follow-ups resolve ("now double it" → 8, live-verified).
- **Phase 25 desktop voice (done)**: hands-free wake-word loop inside `assistant desktop` (`desktop/voice_runner.py`) — agent pipeline as responder, transcripts mirror into the chat panel, voice states drive the orb, and the **orb ring gets real TTS amplitude** (`streaming_tts.block_level` per playback block → `bridge.ttsLevel`, thread-safe). `voice.in_desktop: false` opts out; missing extras/key degrade to text-only with a notification (live-verified). Success path = manual checklist 5.8-5.10 (needs voice-streaming extra + ffmpeg + mic).
- **Phase 25b voice live-test hardening (done)**: partials use `voice.stt_realtime_model` (tiny) so Whisper never runs big twice (CPU saturation = the slowness); voice loop survives failed turns (isolate + notify after 3 + backoff, never dies); ProviderError → short speakable text (never raw 429 JSON); empty wake-catches say so; stdlib third-party log floor INFO (RealtimeSTT spam was 100+ MB/day).
- **Phase 26 follow-up window + LLM failover (done)**: `voice.follow_up_window` (6s default) — after a reply/barge-in the listener `wakeup()`s (RealtimeSTT) so follow-ups need no wake word; silence reverts via `wake_word_timeout`; not opened on empty/failed turns. **`llm.fallback`** (config: groq→gemini): `router.generate` retries once on a different usable provider for retryable failures (streaming exempt; fail-closed on non-retryable/unusable/self). Live-proven with groq's daily cap exhausted: "failing over to 'gemini'" → real answer.
- **Next**: author the orb .mp4 clips; research follow-up query rewriting; vision follow-up; custom wake models + token→TTS streaming.
