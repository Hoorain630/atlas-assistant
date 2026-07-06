# Atlas — Project Guide

Atlas is a modular, **local-first** Windows AI assistant (Jarvis-style). Python 3.13, Poetry-managed, package name `assistant`. The full design lives in **ARCHITECTURE.md** (reference spec — module boundaries, event bus contract, memory design, plugin contract, verified library picks). This file is the working summary plus conventions.

## Commands

```powershell
poetry install                 # deps + editable install (needs Python 3.13)
poetry run assistant           # run the app (or: poetry run python -m assistant)
poetry run assistant -p dev    # run with the 'dev' profile (--debug also available)
poetry run pytest              # tests
poetry run ruff check .        # lint
poetry run ruff format .       # format
poetry run mypy                # strict type check (src/assistant)
```

## Layout (authoritative)

`src/` layout; runtime code under `src/assistant/`. **Where this table and ARCHITECTURE.md §4 disagree on names, this table wins** (ARCHITECTURE.md predates the scaffold: `agent/→brain/+agents/`, `gui/→ui/+desktop/`, `persistence/→database/+models/`).

| Package | Responsibility |
|---|---|
| `core/` | Kernel: event bus, config, logging, errors, composition root. Imports **no** other `assistant.*` package. |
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
- Tests live in `tests/` (pytest, `asyncio_mode=auto`); new subsystems ship with tests for their contract (bus semantics, config precedence, etc.).

## Phase status

- **Phase 0 (done)**: Poetry project, package skeleton, config system with profiles, Loguru + crash handlers, typed event bus, composition root, `python -m assistant` entry point with banner and clean Ctrl+C shutdown, smoke tests.
- **Next (Phase 1)**: `llm/` provider protocol + adapters + router; `database/` engine + migrations; first `brain/` conversation loop (text-only).
