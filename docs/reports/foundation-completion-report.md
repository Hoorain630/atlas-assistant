# Atlas — Phase Completion Report: Foundation

**Phase:** Foundation (project skeleton — "Phase 1" of the implementation plan; charter roadmap "Phase 0")
**Branch:** `feature/foundation` (local only — not yet pushed to GitHub)
**Commits:** `6013ab3` (charter + SDS) → `2f9b97b` (foundation implementation)
**Date:** 2026-07-05
**Verified state:** `uv run atlas` starts and idles cleanly · ruff format/lint clean · mypy `--strict` clean (35 files) · **44 tests passing, 95.5 % coverage** (gate: 90 %)

> Naming note: the completed work is the *foundation skeleton*. No voice, AI, memory,
> automation, or Windows-control features exist yet — by design. This report reflects the
> actual repository state, verified against the filesystem and the quality gates.

---

## 1. Project Folder Structure

```
Atlas/                              (git repo, ~2,100 lines of Python incl. tests)
├── PROJECT-CHARTER.md              Authoritative technology & principles document
├── ATLAS-SDS.md                    Full architecture specification (29 sections)
├── README.md                       Overview + quickstart
├── LICENSE                         Placeholder (all rights reserved until chosen)
├── pyproject.toml                  Package metadata, deps, ruff/mypy/pytest config
├── uv.lock                         Locked dependency graph (committed)
├── mkdocs.yml                      Documentation site configuration
├── .env.example                    Documented env-var names (no values)
├── .gitignore / .gitattributes     Hygiene: venv, logs, data, .env excluded; LF policy
├── .pre-commit-config.yaml         Local fast hooks (ruff, yaml/toml checks, key detection)
├── .github/workflows/ci.yml        CI: format → lint → mypy → pytest (windows-latest)
├── .vscode/                        Shared editor settings + recommended extensions
├── config/
│   ├── default.yaml                Shipped defaults (lowest config layer)
│   ├── development.yaml            ATLAS_ENV=development overrides (DEBUG logging)
│   └── production.yaml             ATLAS_ENV=production overrides
├── src/atlas/
│   ├── __init__.py                 Package + __version__ (0.1.0)
│   ├── __main__.py                 Entry point (python -m atlas / `atlas` script)
│   ├── core/                       Kernel: application, banner, container, errors,
│   │                               health, logging
│   ├── config/                     settings.py (pydantic models), loader.py (layering)
│   ├── events/                     envelope.py (Event, EventPriority), bus.py (EventBus)
│   ├── interfaces/                 service.py (Service Protocol) — the port boundary
│   ├── models/                     health.py (HealthState, HealthStatus)
│   ├── plugins/                    manifest.py (schema + reader), manager.py (lifecycle)
│   ├── database/                   engine.py (SQLite WAL + schema-version bootstrap)
│   ├── utils/                      merge.py (deep_merge for config layering)
│   ├── services/                   Placeholder (feature services from next phase)
│   └── ai/ voice/ memory/ automation/ system/ vision/ web/ ui/
│                                   Placeholder packages (docstring + TODO only)
├── plugins/                        Plugin installation dir (README + manifest format)
├── tests/unit/                     7 test modules, 44 tests (mirror src layout)
├── docs/                           index, setup, development, project-structure
│   └── reports/                    This report
├── scripts/check.ps1               Full local quality gate in one command
├── assets/                         Empty (icons/sounds later; .gitkeep)
├── logs/                           Runtime logs (git-ignored): atlas.log + four streams
└── data/                           Runtime data (git-ignored): atlas.db (+WAL/SHM)
```

## 2. Files Created and Their Purpose

### Source (17 modules, all fully typed and docstring-documented)

| File | Purpose |
|---|---|
| `src/atlas/__init__.py` | Package identity, `__version__` |
| `src/atlas/__main__.py` | Runnable entry point: load config → build app → start → wait → graceful stop; SIGINT/SIGTERM handling; friendly error reporting with exit codes |
| `core/application.py` | `AtlasApplication` — the composition root and lifecycle owner: service registration, ordered startup, startup checks, reverse shutdown, asyncio exception handler |
| `core/container.py` | `ServiceContainer` — typed DI: instances, singleton/transient factories, duplicate/missing-registration errors, diagnostics listing |
| `core/errors.py` | `AtlasError` hierarchy (Configuration/Service/Lifecycle/EventBus/Plugin/Database) with separate technical vs. user-facing messages; global excepthook installer |
| `core/logging.py` | Centralized logging: console + rotating structured-JSON file handlers; dedicated security/conversation/plugin/performance stream files; `get_logger`/`get_stream_logger` |
| `core/health.py` | `HealthService` — aggregates tracked services; worst-state-wins overall |
| `core/banner.py` | ASCII startup banner (console-encoding safe) |
| `config/settings.py` | Pydantic models per domain (`app`, `logging`, `events`, `plugins`, `database`), `extra="forbid"` everywhere |
| `config/loader.py` | Layered loading: default.yaml → env yaml → `ATLAS__SECTION__KEY` env vars; `.env` support; validation → `ConfigurationError` |
| `events/envelope.py` | Immutable `Event` (topic, payload, source, priority, correlation/event IDs, UTC timestamp) + `EventPriority` |
| `events/bus.py` | `EventBus` — async pub/sub: exact/`prefix.*`/`*` topics, per-handler error isolation, `system.error` reporting, fire-and-forget `emit` drained on stop |
| `interfaces/service.py` | `Service` Protocol (name/start/stop/health) — the contract the lifecycle manages |
| `models/health.py` | `HealthState` (StrEnum), `HealthStatus` value object |
| `plugins/manifest.py` | `PluginManifest` schema (id, semver, entry_point, permissions, capabilities) + validated `plugin.yaml` reader |
| `plugins/manager.py` | `PluginManager` — discovery across configured dirs, validation, lifecycle FSM (DISCOVERED→VALIDATED→ACTIVE→UNLOADED / FAILED), health, bus events |
| `database/engine.py` | `Database` — SQLite connect (WAL), `atlas_meta` schema-version bootstrap, threaded I/O via `asyncio.to_thread` |
| `utils/merge.py` | `deep_merge` — recursive dict merge for config layers |

### Placeholders (9 packages)

`ai/`, `voice/`, `memory/`, `automation/`, `system/`, `vision/`, `web/`, `ui/`, `services/` — each a single `__init__.py` stating its future responsibility and referencing charter/SDS. No logic.

### Tests (7 modules, 44 tests)

`test_settings` (config layering/validation), `test_container` (DI), `test_event_bus` (dispatch, wildcards, isolation, no error-recursion), `test_plugins` (discovery, invalid manifests, lifecycle, autoload), `test_database` (bootstrap, reentry, failure paths), `test_application` (full start/stop, checks, cleanup-on-failed-startup), `test_logging_and_errors`, `test_utils_and_health`.

### Configuration, tooling, docs

Covered in §4 and §1 table above; docs: `index.md`, `setup.md`, `development.md`, `project-structure.md`.

## 3. Dependencies Installed and Why

### Runtime (3 — deliberately minimal)

| Package | Version | Why |
|---|---|---|
| `pydantic` | 2.13.4 | Settings and manifest validation with typed models; `extra="forbid"` turns YAML typos into startup errors (charter: types are the design language) |
| `pyyaml` | 6.0.3 | Charter-mandated YAML configuration |
| `python-dotenv` | 1.2.2 | Charter-mandated `.env` support without hand-rolled parsing |

### Development (7)

| Package | Why |
|---|---|
| `pytest` 9.1.1 + `pytest-asyncio` 1.4.0 | Charter-mandated test runner; auto-mode async tests |
| `pytest-cov` 7.1.0 | Enforces the ≥ 90 % coverage gate in the test run itself |
| `ruff` 0.15.20 | Charter-mandated formatter + linter (incl. docstring and async-blocking rules) |
| `mypy` 2.1.0 + `types-pyyaml` | Charter-mandated strict type checking |
| `pre-commit` 4.6.0 | Fast local hooks so broken commits never form |

### Declared but NOT installed (optional extras)

`chromadb` (vector memory), `playwright` (browser), `pyautogui` (desktop), `easyocr`+`opencv-python` (vision), `pyinstaller` (packaging) — declared in `pyproject.toml` extras so the phases that need them activate with one `uv sync --extra …`, while today's install stays light (EasyOCR alone would pull PyTorch).

## 4. Configuration Files and Responsibilities

| File | Responsibility |
|---|---|
| `config/default.yaml` | Every setting's shipped default; the single reference for what is configurable |
| `config/development.yaml` / `production.yaml` | Environment deltas only (dev = DEBUG logging) |
| `.env` (git-ignored) / `.env.example` | Secrets and machine-local overrides; example documents names only |
| Environment variables | `ATLAS_ENV` (environment selection), `ATLAS_CONFIG_DIR` (config location), `ATLAS__SECTION__KEY` (any-value override, YAML-typed) |
| `pyproject.toml` | Dependencies + the entire quality-gate configuration (ruff rules, mypy strict, pytest/coverage) |
| `.pre-commit-config.yaml` | Commit-time hygiene (ruff, YAML/TOML validity, private-key detection) |
| `.github/workflows/ci.yml` | The same four gates on every push/PR, on windows-latest |
| `mkdocs.yml` | Documentation site nav/theme |

Precedence (highest wins): env vars → environment YAML → default YAML. Secrets can never appear in YAML (none exist yet to store).

## 5. Services Implemented

Started in this order; stopped in reverse; all health-tracked:

1. **`events.bus`** (`EventBus`) — the communication fabric. Real, tested behavior: topic matching, error isolation, error-topic reporting, background-task draining.
2. **`database.engine`** (`Database`) — SQLite in WAL mode, `atlas_meta` table with `schema_version=1` bootstrap for future migrations.
3. **`plugins.manager`** (`PluginManager`) — real discovery/validation/state machine; publishes `plugin.discovered/loaded/unloaded`.

Supporting (not lifecycle-managed): `ServiceContainer`, `HealthService`, config loader, logging system, error handling.

## 6. Placeholder Modules (Intentionally Incomplete)

| Placeholder | Waits for |
|---|---|
| `atlas/ai/` | OpenAI provider adapter, planner, reasoning, tool calling (next phase) |
| `atlas/voice/` | Audio pipeline, wake word, Cartesia STT/TTS adapters (next phase) |
| `atlas/memory/` | ChromaDB stores, retrieval/update pipelines |
| `atlas/automation/` | Workflow engine, scheduler, routines |
| `atlas/system/` | Windows integration (files, windows, clipboard, power, …) |
| `atlas/web/` | Playwright browser automation |
| `atlas/vision/` | EasyOCR + OpenCV screen analysis (Phase 3+) |
| `atlas/ui/` | Tray, local API, permission dialogs |
| `atlas/services/` | Feature service composition |
| `PluginManager.load/unload` | State machine only — **no plugin code is imported** yet (entry_point validated but unused; sandboxing/SDK is next-phase work) |
| `logs/` streams | security/conversation/plugin/performance files exist and work, but nothing writes to them yet |

## 7. Startup Sequence

`uv run atlas` → `main()`:

1. **Configuration** — `.env` loaded; `default.yaml` + `<env>.yaml` + `ATLAS__*` env vars deep-merged; validated into `AtlasSettings` (any unknown key or bad value aborts with a precise message).
2. **Signal handlers** — SIGINT/SIGTERM route to `request_shutdown` via `call_soon_threadsafe`.
3. **Logging** — console + rotating JSON file handlers installed; stream files created.
4. **Global exception handlers** — sys.excepthook + asyncio loop handler → CRITICAL log.
5. **Composition root** — container registrations: settings instance; factories for EventBus, Database, PluginManager, HealthService.
6. **Ordered service start** — bus → database (connect, WAL, schema bootstrap) → plugin manager (directory scan, manifest validation, `plugin.discovered` events). Any failure stops already-started services in reverse and aborts — no half-started state.
7. **Startup checks** — schema version matches expected; aggregate health not FAILING.
8. **Readiness** — `system.startup` event published; banner printed (version, environment, plugin count, health); "Core infrastructure initialized - ready for future modules."
9. **Idle** — awaits shutdown signal.

Observed cold start: well under 1 second to ready.

## 8. Shutdown Sequence

On Ctrl+C / SIGTERM / `request_shutdown()`:

1. `wait_for_shutdown` returns; `finally` guarantees `stop()` runs.
2. `system.shutdown` event published (failure logged, never blocks shutdown).
3. Services stopped in **reverse** order — plugin manager (unloads ACTIVE plugins) → database (connection closed) → bus (drains fire-and-forget tasks, then refuses publications). Each stop is individually error-isolated.
4. "Atlas shut down cleanly." logged; exit code 0. `stop()` is idempotent.

## 9. Current Capabilities

- Starts, idles, and shuts down cleanly as a real application (`uv run atlas` / `python -m atlas`).
- Validated, layered, environment-aware configuration with typo rejection.
- Production-grade logging: rotating structured JSON + per-concern stream files.
- Working event bus any future module can plug into today (with failure isolation).
- Plugin discovery: drop a directory with a valid `plugin.yaml` into `plugins/` and Atlas discovers, validates, tracks, and health-reports it at next startup.
- SQLite store ready for feature schemas via the schema-version mechanism.
- Full quality machinery: one-command local gate, CI pipeline, pre-commit, 95.5 % coverage.

## 10. Not Implemented Yet (by design)

Voice (capture/NS/VAD/wake word/STT/TTS) · AI (providers, intent, planning, reasoning, tool calling) · memory (ChromaDB, RAG, profile) · **permission manager / execution gateway / audit log** · Windows integration (files, windows, clipboard, power, registry, shell) · browser & desktop automation · OCR/vision · workflows/scheduler · plugin *code* loading, sandboxing, SDK · tray/dashboard/any UI · packaging (PyInstaller/MSI) · telemetry/crash reporting · cross-process architecture (audio process, plugin hosts).

## 11. Engineering Decisions Made This Phase

1. **Requested folder layout over SDS layered layout** — the mandated `core/ai/voice/...` structure won over the SDS's `domain/ports/application/infrastructure`; the boundary discipline survives via `interfaces/` + the vendor-imports-only-in-adapters rule (lint/review enforced).
2. **Heavy dependencies as uv extras** — keeps `uv sync` seconds-fast and the venv small until each phase needs its tools.
3. **Pydantic for validation** — settings and manifests; consistent with the charter's coding philosophy.
4. **Hand-rolled minimal DI container** (~60 lines) instead of a framework — the need (typed register/resolve at one composition root) doesn't justify a dependency.
5. **Event bus dispatches inline (gather) rather than through priority queues** — the envelope already carries `priority` and correlation IDs, so queue lanes can be added without changing any subscriber.
6. **`StrEnum` + frozen dataclasses** for domain values; strict mypy from day one.
7. **Fail-safe startup** — partial-startup rollback implemented now, so later services inherit correct crash semantics for free.
8. **`.env`/env-vars as the only secret channel**, enforced socially now and testable later (no secrets exist yet).
9. **Coverage gate set at 90 % with `__main__.py` omitted** — signal-handler wiring is exercised manually; everything else is unit-tested.

## 12. Deviations from the SDS

| Deviation | Rationale / resolution |
|---|---|
| **Single process, not multi-process** (SDS §5.3: audio proc, kernel, plugin hosts) | Foundation runs everything in one process. Acceptable now (no audio, no third-party code). The bus is the seam where process bridging will be introduced — SDS topology becomes real when voice and plugin code-loading arrive. |
| **Folder structure** differs from SDS §21 | Superseded by the Phase-1 implementation directive (see §11.1). SDS §21 should be amended. |
| **Bus is events-only** — no command/query dispatch, priority lanes, dead-letter store, transactional outbox (SDS §9) | Deferred; envelope contract is forward-compatible. |
| **No permission manager yet** (SDS §13) | Nothing executes yet, so nothing needs gating — but it **must land before any execution capability** (see §15). |
| **Plugin lifecycle simplified** (5 states vs. SDS §14.3's 9) | Foundation subset; extra states (RESOLVED, PERMISSIONED, DEGRADED, QUARANTINED) arrive with real loading. |
| **SQLite not encrypted** (SDS: encrypted at rest) | No user data stored yet; encryption decision (SQLCipher vs DPAPI-wrapped) due before conversation history ships. |
| Charter-vs-SDS stack deltas (OpenAI/Cartesia/ChromaDB/EasyOCR…) | Pre-existing, documented in charter §Document control; SDS amendment still pending. |

## 13. Technical Debt Introduced

1. **SDS not yet amended** to match the charter stack and the actual folder layout — two documents disagree with the code on paper. (Small, but it's doc-drift.)
2. **Pre-commit pins ruff v0.4.10 while the project uses 0.15.20** — hook and CI could disagree on formatting. Fix: bump the rev (one line).
3. **`Database` exposes a synchronous connection** used via `to_thread` only at the edges; a per-call async discipline (or `aiosqlite`) should be decided before feature schemas make heavy use of it.
4. **`glob("*/plugin.yaml")` discovery is non-recursive and case-sensitive** — fine for the documented layout, but undocumented edge cases (symlinks, nested dirs) are untested.
5. **Duplicate-plugin-id policy is "first wins, warn"** — deterministic only because discovery sorts paths; a real conflict policy belongs to the SDK phase.
6. **`LICENSE` is still a placeholder** — blocks any public distribution.
7. **Coverage omits `__main__.py`** — acceptable, but an e2e "spawn the process, watch banner, send Ctrl+C" test would close the gap honestly.
8. **`config/` path is CWD-relative** — fine for dev; PyInstaller packaging will need executable-relative resolution (noted in loader docstring).

## 14. Suggested Improvements (next natural steps)

1. **Amend the SDS** (§21 folder structure, stack deltas) — kills debt item 1.
2. **Bump ruff in `.pre-commit-config.yaml`** to match the installed version.
3. **Add an integration test tier** (`tests/integration/`) with the process-spawn smoke test.
4. **Introduce the permission-manager + execution-gateway skeleton *before* any capability exists** — structural security is cheapest when there's nothing to retrofit.
5. Add `ADR/` directory and backfill ADR-001…005 for the decisions in §11 (charter requires ADRs for mandatory-section changes).
6. Wire the four log streams to their intended writers as their subsystems arrive (security stream should be first, with the permission manager).
7. Decide the at-rest encryption approach (SQLCipher vs DPAPI) before conversation history lands.
8. Consider `uv run poe`-style task aliases or a `justfile` so `check` works identically across shells (check.ps1 is PowerShell-only).

## 15. Readiness Assessment for the Next Phase

**Verdict: READY**, with two ordering conditions.

| Readiness criterion | Status |
|---|---|
| Skeleton runs, starts, stops cleanly | ✅ verified by run + tests |
| Quality gates green (ruff, mypy strict, pytest ≥ 90 %) | ✅ 95.5 % coverage, zero warnings |
| Future modules can plug in without refactoring | ✅ bus + DI + Service protocol + config domains are the plug points; placeholder packages reserve the namespaces |
| Config/logging/error foundations for real features | ✅ implemented and tested |
| CI + pre-commit + docs for team development | ✅ (CI unexercised until first push to GitHub) |
| Charter principles enforceable | ⚠️ mostly (lint + review); import-linter contracts (no cross-module imports, vendor-SDK isolation) not yet codified — add when the first adapter lands |

**Conditions for the next phase:**

1. **Security first:** implement the permission manager, execution gateway, and audit log (writing to the already-existing security stream) *before or alongside* the first executable capability — never after.
2. **Push & CI validation:** the repo exists only locally; create the GitHub repo and let CI run once before feature work begins (needs your approval to push).

The recommended next milestone, per the charter roadmap, is the **conversational loop**: voice pipeline interfaces + Cartesia adapters, the OpenAI provider adapter behind `AiProviderPort`, and the permission/execution spine — in that architectural order: interfaces → security spine → adapters → features.

---

*End of Foundation Phase Completion Report.*
