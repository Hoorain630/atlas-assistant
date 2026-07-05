# Atlas — Project Charter & Technology Decisions Document

**Product:** Atlas — AI Operating System Companion for Windows
**Document type:** Project Charter / Technology Decision Record (authoritative)
**Version:** 1.0
**Date:** 2026-07-05
**Owner:** Chief Software Architect
**Status:** Ratified — governs all future engineering decisions

### Document control

- This charter is the **highest-authority engineering document** on the project. Where any other document (including the existing `ATLAS-SDS.md` architecture draft) conflicts with this charter, **this charter wins** and the other document must be amended.
- Superseded decisions from the earlier SDS draft, now overridden here: default AI provider is **OpenAI** (was Anthropic-first), STT is **Cartesia** (was local faster-whisper-first), vector database is **ChromaDB** (was Qdrant), OCR is **EasyOCR** (was Windows.Media.Ocr/Tesseract), desktop automation includes **PyAutoGUI** (was SendInput-only), package management is **uv** (was unspecified), packaging is **PyInstaller** (was open).
- Changes to any "Mandatory" section require a written decision record (ADR) approved by the architect. Everything else may evolve through normal review.

---

## Table of Contents

1. [Executive Summary](#1-executive-summary)
2. [Product Vision](#2-product-vision)
3. [Project Scope](#3-project-scope)
4. [Functional Goals](#4-functional-goals)
5. [Non-Functional Goals](#5-non-functional-goals)
6. [Mandatory Technology Stack](#6-mandatory-technology-stack)
7. [Development Environment](#7-development-environment)
8. [Engineering Principles](#8-engineering-principles)
9. [Security Principles](#9-security-principles)
10. [Coding Philosophy](#10-coding-philosophy)
11. [Technology Justifications](#11-technology-justifications)
12. [Known Constraints](#12-known-constraints)
13. [Future Expansion Strategy](#13-future-expansion-strategy)
14. [Risks and Assumptions](#14-risks-and-assumptions)
15. [High-Level Development Roadmap](#15-high-level-development-roadmap)

---

## 1. Executive Summary

Atlas is a production-grade, locally installed AI Operating System Companion for Windows 11. It converses naturally by voice, reasons and plans before acting, remembers across sessions, learns the user's preferences, and operates the machine on the user's behalf — files, applications, browser, workflows, and system operations — always through an explicit, permission-based safety model.

Atlas is **not a chatbot** and **not merely a voice assistant**. It is a long-lived software platform: a small stable core surrounded by replaceable modules and plugins, built to grow over years — from a voice-controlled assistant (MVP), to an extensible automation platform (V1), to a perceptive, bounded-autonomy companion (V2+).

This charter fixes the technical foundation so that every future decision is made once, consistently:

- **Language & runtime:** Python 3.12+, asyncio-first, fully type-annotated.
- **Style:** Clean/Hexagonal architecture, plugin-based, event-driven, dependency-injected, SOLID.
- **AI:** OpenAI initially, behind a provider abstraction that admits Anthropic, Gemini, Azure OpenAI, OpenRouter, Ollama, LM Studio, and local models without application changes.
- **Voice:** Cartesia STT and TTS (streaming, interruptible), behind common interfaces; on-device noise suppression, VAD, and configurable multi-wake-word detection.
- **Data:** SQLite for structured/local data; ChromaDB for vectors, semantic memory, and RAG.
- **Safety:** nothing dangerous executes without permission; no secrets in code or config; every action attributable and auditable.

The charter's purpose is durability: a contributor joining in year three should be able to read this document and understand not just *what* we chose, but *why*, and what is allowed to change.

---

## 2. Product Vision

### 2.1 Vision statement

> Atlas turns a Windows PC from a tool you operate into a companion you work with — one that listens when addressed, remembers how you like things done, plans before it acts, explains what it did, and never performs a dangerous operation without your explicit consent.

### 2.2 Primary responsibilities

Atlas exists to deliver, over its lifetime, the following capabilities as first-class product pillars:

| Pillar | Meaning |
|---|---|
| Natural voice conversation | Wake-word activated, streaming, interruptible, multi-turn dialogue that feels like speech, not dictation |
| Desktop automation | Operating Windows itself: windows, apps, settings, input |
| File management | Finding, organizing, moving, and safely deleting the user's files |
| Browser automation | Driving the web: navigation, extraction, forms, multi-step flows |
| Application control | Launching, focusing, arranging, and operating installed applications |
| Workflow automation | User-defined and learned multi-step routines, scheduled or triggered |
| Multi-agent reasoning | Specialized cooperating agents rather than one monolithic prompt |
| Long-term memory | Episodic, semantic, and preference memory that persists and stays user-controllable |
| Preference learning | Adapting verbosity, defaults, and suggestions to the individual |
| Windows integration | Deep, native-feeling OS integration (notifications, clipboard, power, scheduler) |
| Plugin support | Every integration is a plugin against a stable SDK; the ecosystem is the product |
| Future autonomous execution | Bounded, user-granted autonomy for trusted routines — never autonomy by default |

### 2.3 Product values (non-negotiable)

1. **Safety before capability.** A less capable Atlas that never destroys data beats a brilliant one that sometimes does.
2. **Transparency.** The user can always inspect what Atlas heard, decided, did, and remembered.
3. **Permission-based execution.** Consequence requires consent, scaled to severity.
4. **Privacy.** Local-first data; audio and personal data leave the machine only for declared, user-visible purposes.
5. **The user owns the assistant.** Memory is editable and deletable; behavior is configurable; nothing is a black box the user cannot open.

---

## 3. Project Scope

### 3.1 In scope (product lifetime)

- Windows 11 desktop application: background voice service, system tray presence, settings/dashboard UI.
- Full voice pipeline: noise suppression, VAD, configurable wake words with confidence thresholds, streaming STT, streaming interruptible TTS.
- Conversational AI with intent understanding, planning, multi-step reasoning, and tool/capability calling.
- Multi-agent coordination for specialized tasks (research, files, browser, system, scheduling, vision).
- Persistent memory: conversation history, episodic/semantic memory, user profile, preferences; RAG over user-approved knowledge.
- Execution surface: file management, application and window control, browser automation, desktop/GUI automation, clipboard, notifications, power operations, shell commands (gated), OCR and screen analysis.
- Workflow engine, scheduler, and routine management.
- Plugin framework with isolation, permissions, and lifecycle management.
- Permission and audit system governing all execution.
- Packaging, updates, documentation, and a full automated test suite.

### 3.2 Out of scope (this charter's horizon)

- Cloud-hosted or multi-tenant SaaS deployment (Atlas is a local product).
- Mobile apps (companion app is a future-expansion item, §13).
- Non-Windows platforms as shipping targets (architecture must allow them; we do not ship them yet).
- Fully unattended autonomy over dangerous operations (permanently out of scope by policy, not schedule).
- Training custom foundation models (we consume models; we do not train them).

### 3.3 Explicitly deferred (designed-for, built later)

Vision-guided GUI automation at scale, webcam input, speaker identification, plugin marketplace, remote access, smart home, multi-user profiles, offline-only mode with local models.

---

## 4. Functional Goals

Grouped goals with charter-level acceptance meaning (detailed requirements live in the SDS).

### 4.1 Voice interaction

- G-V1: Continuous, low-cost background listening; processing gated by VAD so idle cost is near zero.
- G-V2: Multiple user-configurable wake words, each with adjustable confidence thresholds; add/remove without restart.
- G-V3: Streaming recognition — the user sees/hears Atlas understanding *while* they speak.
- G-V4: Streaming synthesis with barge-in: user speech interrupts Atlas mid-sentence and is acted on.
- G-V5: Text input is always available and functionally equivalent to voice.

### 4.2 Understanding & reasoning

- G-R1: Every actionable request produces an explicit plan before anything executes.
- G-R2: Multi-step tasks decompose into steps with per-step permission classification.
- G-R3: Specialized agents handle domain work; a coordinator owns decomposition and delegation.
- G-R4: Ambiguity produces a clarifying question, not a guess with side effects.
- G-R5: Results are validated after execution; Atlas reports honest failure rather than assumed success.

### 4.3 Memory & learning

- G-M1: Conversation context persists within and across sessions.
- G-M2: Long-term memory distinguishes episodes (what happened), facts (what is true), and preferences (what the user likes).
- G-M3: Semantic retrieval augments every relevant response (RAG) within a fixed latency budget.
- G-M4: The user can view, correct, and delete any memory; "forget that" works by voice.
- G-M5: Preference learning proposes adaptations; it does not silently change behavior.

### 4.4 Execution & automation

- G-E1: Files: search, open, organize, move, rename; deletion is staged (recycle bin) and undoable where the OS allows.
- G-E2: Applications and windows: launch, close, focus, arrange, across monitors and virtual desktops.
- G-E3: Browser: navigate, extract, fill, and complete multi-step web tasks via Playwright.
- G-E4: Desktop automation prefers semantic control (Windows UI Automation) and falls back to visual/coordinate control (PyAutoGUI + OpenCV/EasyOCR) only when semantics are unavailable.
- G-E5: Workflows: user-defined routines with time, event, and voice triggers; resumable after interruption.
- G-E6: System operations (power, shell, settings) exist but sit behind the strictest permission tier.

### 4.5 Platform

- G-P1: Every integration ships as a plugin using the same SDK offered to third parties.
- G-P2: Plugins are isolated: a failing plugin degrades one capability, never the assistant.
- G-P3: All configuration is file-based (YAML/.env), validated, and documented.
- G-P4: The system runs headless; UI is an optional client, never a dependency.

---

## 5. Non-Functional Goals

Charter-level targets; the SDS refines them into per-stage budgets and CI gates.

| Quality | Goal | Charter target |
|---|---|---|
| **Performance** | Interactive at the speed of conversation | End of utterance → first spoken audio ≤ 1.5 s (p50) for simple requests; wake acknowledgment ≤ 300 ms |
| **Low latency** | Streaming end-to-end | Partial transcripts ≤ 400 ms behind speech; TTS starts on first sentence, not full response |
| **Reliability** | Always there when addressed | ≥ 99.5 % crash-free sessions; listening availability ≥ 99.9 % while running; automatic recovery of failed subsystems |
| **Fault tolerance** | Failure is partial, never total | A crashing plugin, provider outage, or UI failure never stops the core; every external call has a timeout and a fallback or honest error |
| **Security** | Consequence requires consent | 100 % of executions pass the permission layer; dangerous actions always require explicit confirmation; complete audit trail |
| **User privacy** | Local-first | No audio persisted or transmitted before wake confirmation; local stores encrypted; telemetry strictly opt-in and content-free |
| **Resource footprint** | A good citizen on the user's PC | Idle CPU ≤ 3 %; idle RAM ≤ 500 MB (core, excluding optional local models) |
| **Extensibility** | The ecosystem is the product | A competent third party ships a working plugin in ≤ 1 day using SDK + docs alone |
| **Scalability** | Grows with the user's world | No perceptible degradation at 50 plugins, years of history, 1 M+ memory vectors |
| **Maintainability** | Built for years | Any vendor adapter replaceable in days without touching business logic; all mandatory decisions documented with rationale (this charter + ADRs) |
| **Testability** | Provable, not assumed | ≥ 90 % test coverage; every subsystem testable in isolation; permission paths at 100 % |

---

## 6. Mandatory Technology Stack

These decisions are **fixed**. Changing any row requires an approved ADR referencing this charter.

### 6.1 Core

| Concern | Decision | Notes |
|---|---|---|
| Language | **Python 3.12+** | Single language for the core; full type annotation required |
| Concurrency | **asyncio** | Async-first for all I/O; CPU-bound work in executors/worker processes |
| Target platform | **Windows 11** (primary) | Windows 10 best-effort; Linux/macOS enabled by design, not shipped |
| Package manager | **uv** | Dependency resolution, locking, and tool running |
| Virtual environment | **Python venv** (uv-managed) | One venv per checkout; never install into system Python |
| Architecture style | **Plugin-based · Event-driven · Clean/Hexagonal · DI · SOLID · Service-oriented modules · Separation of concerns** | Detailed in the SDS; principles enforced per §8 |

### 6.2 AI & voice

| Concern | Decision | Notes |
|---|---|---|
| AI provider (initial) | **OpenAI** | Behind a provider abstraction (interface + adapter); no OpenAI import outside its adapter |
| Future AI providers | Anthropic, Google Gemini, Azure OpenAI, OpenRouter, Ollama, LM Studio, local models | Added as adapters only; zero application-layer change |
| Speech-to-Text | **Cartesia STT** (streaming) | Behind a common STT interface; replaceable per-config |
| Text-to-Speech | **Cartesia TTS** (streaming, interruptible) | Behind a common TTS interface; barge-in is a hard requirement |
| Voice processing | Noise suppression · VAD · multiple configurable wake words with confidence thresholds · streaming recognition & synthesis | Wake word and VAD run **on-device**; specific libraries are architecture-level choices behind interfaces, not charter-fixed |

### 6.3 Data & configuration

| Concern | Decision | Notes |
|---|---|---|
| Relational store | **SQLite** | Configuration state, user profile, conversation history, local metadata; WAL mode; encrypted at rest |
| Vector database | **ChromaDB** | Long-term memory, semantic search, RAG, user knowledge; local persistent mode |
| Configuration | **YAML + .env + environment variables** | Layered: defaults → user YAML → .env → environment; schema-validated |
| Secrets | Environment / OS credential storage — **never in YAML, never in code, never in the repo** | `.env` is git-ignored; `.env.example` documents names only |

### 6.4 Automation & perception

| Concern | Decision | Notes |
|---|---|---|
| Browser automation | **Playwright** | Async API; the only sanctioned browser-driving path |
| Desktop automation | **Windows UI Automation** (primary) + **PyAutoGUI** (fallback) | Semantic-first rule: UIA when an element tree exists; PyAutoGUI only as declared fallback |
| OCR | **EasyOCR** | Behind an OCR interface |
| Computer vision | **OpenCV** | Template matching, screen analysis support, image preprocessing for OCR |

### 6.5 Quality & delivery

| Concern | Decision | Notes |
|---|---|---|
| Testing | **pytest** (+ pytest-asyncio) | Coverage target **≥ 90 %**; enforced in CI |
| Formatting & linting | **Ruff** | Formatter + linter; zero-warning policy on merge |
| Type checking | **mypy** | Strict mode on core layers; CI-gated |
| Logging | **Python `logging`** | Structured (JSON) handlers; streams: application, security, conversation, plugin, performance |
| Packaging | **PyInstaller** | Single distributable; **MSI installer** in the future |
| Documentation | **Markdown + MkDocs** | Docs live in-repo, versioned with code; published site from CI |

---

## 7. Development Environment

| Element | Standard |
|---|---|
| Editor | **Visual Studio Code** — shared workspace settings and recommended-extensions list committed to the repo (Python, Ruff, mypy, YAML, Even Better TOML) |
| Version control | **Git**, hosted on **GitHub** |
| Branching | Feature branches (`feature/…`, `fix/…`) → pull request → review → merge; `main` is always releasable; no direct commits to `main` |
| Commits | Conventional Commits (`feat:`, `fix:`, `chore:`, `docs:`, `refactor:`, `test:`) |
| CI | GitHub Actions on every push/PR: Ruff (format + lint) → mypy → pytest with coverage gate → package build check |
| Reviews | Every PR reviewed; architecture-affecting changes require an ADR before merge |
| Environment setup | `uv` creates and populates the venv from the committed lockfile; a new machine reaches "tests green" with a documented three-step setup |
| Secrets in dev | `.env` (git-ignored) locally; GitHub Actions secrets in CI; never in code, config, or logs |
| Issue tracking | GitHub Issues + milestones aligned to the roadmap phases (§15) |

---

## 8. Engineering Principles

Each principle is mandatory and carries an enforcement mechanism — a principle without enforcement is a suggestion.

| # | Principle | Enforcement |
|---|---|---|
| E1 | **No hardcoded secrets or API keys** | Secret-scanning in CI; config lint rejects credential-shaped values in YAML; code review checklist |
| E2 | **No business logic inside the UI** | UI consumes a local API only; architectural review; UI layer has no imports from domain internals |
| E3 | **Every subsystem independently testable** | Every subsystem ships with in-memory fakes for its dependencies; "can it be tested alone?" is a merge criterion |
| E4 | **Every external dependency behind an interface** | Vendor SDK imports allowed only inside that vendor's adapter module; import-linter rule in CI |
| E5 | **Every plugin isolated** | Plugins access the system only through the SDK surface; failures are contained and never propagate to the core |
| E6 | **Every dangerous action requires permission** | Single execution gateway owns all executors; permission check is structurally unavoidable; 100 % test coverage on permission paths |
| E7 | **Single responsibility per module** | Module docstring must state its one responsibility; review rejects "and" responsibilities |
| E8 | **Composition over inheritance** | Plugin/service APIs are protocol- and composition-based; inheritance across module boundaries is disallowed |
| E9 | **No circular dependencies** | import-linter contract in CI fails the build on cycles |
| E10 | **Loose coupling** | Modules communicate through events and interfaces, never through another module's internals |
| E11 | **Async where appropriate** | All I/O paths async; blocking calls in async contexts flagged by lint; CPU-bound work off the event loop |
| E12 | **Dependency injection everywhere** | All services take dependencies via constructor; no global singletons or service locators outside composition roots |
| E13 | **Every public interface documented** | Docstrings required on public API (lint-enforced); SDK docs generated into MkDocs |
| E14 | **All code type-annotated** | mypy strict on core layers; untyped defs fail CI |
| E15 | **Every module replaceable without affecting unrelated modules** | The interface + event contract is the module boundary; replacing an implementation must require zero changes outside it — verified by shared contract tests per interface |

---

## 9. Security Principles

1. **Permission-tiered execution.** Every executable capability carries a severity classification (safe / moderate / dangerous). Safe executes silently; moderate requires a confirmation; dangerous requires explicit, specific confirmation naming exact targets. Classification is declared in code/config and reviewed — never inferred at runtime by the AI.
2. **Single gateway.** All execution flows through one gateway that performs classification, permission verdict, and audit. No component other than the gateway may hold executor references.
3. **Audit everything consequential.** Moderate and dangerous actions are recorded in an append-only audit log: what, when, why (correlation to the user request), verdict, outcome.
4. **Least privilege for plugins.** Plugins declare needed permissions in a manifest; users grant them; grants are revocable; undeclared access is blocked, not just discouraged.
5. **Secrets hygiene.** API keys and credentials live in environment/OS credential storage; they never appear in source, YAML, logs, crash reports, or prompts. Log scrubbing is automatic.
6. **Untrusted content stays untrusted.** Anything read from the web, files, OCR, or plugin output is treated as data, not instructions, when placed into model prompts; sensitive tool access is withheld or escalated while untrusted content is in context (prompt-injection defense).
7. **Privacy by default.** No pre-wake audio persistence or transmission; conversation and memory stores are local and encrypted; any cloud transmission (STT, LLM) is visible in settings; telemetry is opt-in and content-free.
8. **Reversibility bias.** Prefer undoable forms of every operation (recycle-bin deletes, snapshots before edits); state undoability in the confirmation.
9. **Kill switch.** A global stop (voice + tray) immediately cancels all in-flight actions.
10. **Fail closed.** Ambiguity, timeout, or error in the permission path results in denial, never default-allow.

---

## 10. Coding Philosophy

- **Boring in the small, ambitious in the large.** The product vision is bold; the code should be unexciting — obvious names, small functions, standard library first, cleverness only where measured need exists.
- **Types are the design language.** We model the domain in typed structures (dataclasses/pydantic models, `Protocol` interfaces, `Enum`s) before writing behavior. If it can't be typed clearly, it isn't understood yet.
- **Interfaces are promises.** A public interface (SDK, ports, event contracts) changes rarely, deliberately, and with deprecation windows. Internals change freely.
- **Errors are part of the API.** Every operation defines what failure looks like; exceptions are typed and handled at boundaries; silent failure is a defect, not a style.
- **Async discipline.** The event loop is sacred: no blocking I/O, no long computation on it. Anything slow gets a timeout, a cancellation path, and a fallback.
- **Tests are the specification.** ≥ 90 % coverage is the floor, not the goal — the goal is that every behavior we promise (especially every permission rule) has a test that fails if the promise breaks.
- **Data over code.** Prompts, workflows, permission policies, wake words, and configuration are versioned data, editable and diffable — not logic buried in Python.
- **Comments explain *why*, code explains *what*.** Comment constraints, trade-offs, and invariants; never narrate the obvious.
- **Delete freely.** Unused code is a liability; the repo's history is the archive.
- **Production-grade by default.** No "temporary" hacks without a tracked issue and a removal date.

---

## 11. Technology Justifications

| Decision | Why it wins | Accepted trade-off |
|---|---|---|
| **Python 3.12+** | Unmatched ecosystem for the project's center of gravity: speech, AI providers, vectors, automation (Playwright, UIA bindings, OpenCV, EasyOCR all first-class). Fast iteration for a long-evolving product; 3.12's performance and typing improvements matter at our scale | Not the fastest runtime; real-time audio needs care (isolated audio path, native-extension DSP). Mitigated by architecture, and any hot component can later be replaced behind its interface |
| **uv** | Order-of-magnitude faster installs, deterministic lockfiles, single tool for venv + deps + tool-running; ideal for CI reproducibility | Younger than pip/poetry; mitigated by standard `pyproject.toml` (escape hatch to pip is trivial) |
| **OpenAI first** | Strongest general tool-calling reliability and structured-output support today, best-documented API — right choice for building the *abstraction* against a dependable reference | Vendor dependence and cloud cost — which is exactly why the provider interface is mandatory from day one |
| **Provider abstraction (all AI/speech)** | The AI market shifts quarterly; adapters make provider choice a config value, protect against pricing/deprecation shocks, and enable local models for privacy-sensitive users | A thin layer of indirection and a "lowest common denominator" risk — managed by capability flags per provider rather than dumbing down the interface |
| **Cartesia STT + TTS** | Purpose-built for real-time streaming voice agents: very low first-byte latency, natural voices, streaming both directions — the exact profile a barge-in-capable companion needs; one vendor for both simplifies the voice loop | Cloud dependency for the voice path (constraint §12); mitigated by the STT/TTS interfaces, enabling local fallbacks (e.g., Whisper-class STT, local TTS) later without redesign |
| **SQLite** | Zero-ops, transactional, single-file, superb Python support, FTS for keyword search; perfect for a local desktop product | Single-writer concurrency limits — acceptable for one-user local workloads; WAL mode covers our needs |
| **ChromaDB** | Embedded, Python-native, zero-infrastructure vector store with persistence and metadata filtering; ideal developer ergonomics for local RAG at our scale (≤ low millions of vectors) | Less headroom than server-grade stores at extreme scale — behind the vector-store interface, so migration is an adapter swap if ever needed |
| **Playwright** | The most reliable modern browser automation: auto-waiting, multi-browser, async-native, strong selectors — dramatically less flaky than alternatives | Bundles browser binaries (size); manageable in packaging |
| **Windows UIA primary / PyAutoGUI fallback** | UIA reads the semantic element tree — robust to layout/resolution changes and the only accessible-grade approach; PyAutoGUI covers apps with no automation tree | Two mechanisms to maintain; mitigated by the semantic-first rule making PyAutoGUI a declared, logged fallback only |
| **EasyOCR + OpenCV** | Local OCR (privacy, offline) with good multi-font/multi-language accuracy; OpenCV supplies preprocessing and template matching that lift OCR accuracy and enable visual element location | EasyOCR's deep-learning models cost memory/first-run download; loaded lazily, only when vision features are used |
| **asyncio** | The product is I/O-shaped: audio streams, websockets, HTTP streams, subprocess control, event dispatch — exactly asyncio's home ground; one concurrency model keeps the codebase learnable | Discipline required (blocking-call hygiene); enforced by lint and review (E11) |
| **pytest / Ruff / mypy** | The modern Python quality triad: expressive tests, one fast tool replacing five linters/formatters, and static guarantees that make refactoring a large codebase safe | mypy strictness has a learning cost; paid once, repaid on every refactor |
| **PyInstaller → MSI** | Proven route to a self-contained Windows distributable now, with a standard enterprise-friendly installer path later | Large bundle size and antivirus false-positive risk — mitigated by code signing and installer metadata |
| **YAML + .env** | Human-readable, comment-friendly configuration; industry-standard secrets separation | YAML foot-guns (typing surprises) — mitigated by schema validation on load |
| **MkDocs** | Docs-as-code in the same repo and review flow; Material theme gives a professional site with zero bespoke tooling | None significant |

---

## 12. Known Constraints

| # | Constraint | Consequence we accept / manage |
|---|---|---|
| C1 | **Voice path requires network** (Cartesia STT/TTS, OpenAI) | Offline = degraded mode (text I/O, cached knowledge, queued actions) until local fallback adapters ship (§13). Failover behavior must be graceful, honest, and fast |
| C2 | **Post-wake audio leaves the machine** | Privacy stance: wake word + VAD are on-device; only post-wake, user-addressed audio streams out; this is disclosed in settings. Local STT option is a committed future adapter |
| C3 | **Windows-only shipping target** | All OS access must still go through interfaces (E4) so the Windows dependency stays in adapters — this is what keeps §13 expansion honest |
| C4 | **Python runtime limits** | GIL and GC constrain real-time audio and heavy CPU work; the design isolates the audio path and offloads CPU-bound work; we accept that some future component may need a native extension |
| C5 | **Per-token / per-minute cloud costs** | Cost is a first-class routing concern: cheap/small models for classification, strong models for planning; budgets and usage visibility built in from MVP |
| C6 | **Admin-level operations** | Atlas runs as the user, not elevated; operations requiring elevation prompt through standard Windows UAC and are always in the dangerous tier |
| C7 | **App-store / AV ecosystem** | Unsigned Python executables trip antivirus heuristics; code signing is mandatory before public distribution |
| C8 | **GUI automation fragility** | Apps change; coordinate-based automation breaks. Semantic-first rule plus per-app plugins is the managed answer; we accept ongoing maintenance cost here |
| C9 | **Single primary user per install (initially)** | Data model is namespaced for multi-profile from day one, but product flows assume one user until §13 delivers profiles |
| C10 | **90 % coverage target** | Meaningful coverage costs development time; we accept slower feature velocity in exchange for refactoring safety in a long-lived codebase |

---

## 13. Future Expansion Strategy

The rule for every expansion: **it must land as new adapters, plugins, or configuration — never as a rewrite.** That property is what §6–§8 exist to guarantee.

| Expansion | Path (no redesign required because…) |
|---|---|
| Additional AI providers (Anthropic, Gemini, Azure, OpenRouter) | New adapter behind the provider interface + entry in model-routing config |
| Local models (Ollama, LM Studio, future) | Same provider interface; enables a "local-only privacy mode" once local STT/TTS adapters also exist |
| Local STT/TTS fallbacks | New adapters behind the STT/TTS interfaces; failover chain in config |
| Linux / macOS | OS access already isolated in platform adapters (files, windows, input, notifications); port = implement those adapters + platform packaging. UIA/PyAutoGUI equivalents per platform |
| Vision growth (screen understanding, webcam) | Vision capabilities are plugins consuming the OCR/CV interfaces; webcam is a new input adapter, feature-flagged and opt-in |
| Plugin marketplace | The SDK, manifest, permissions, and isolation model are built first-party from V1; marketplace adds distribution (signing, review, updates), not new architecture |
| Bounded autonomy | The permission system gains standing grants per routine; the execution gateway and audit log already provide the control plane |
| Mobile companion & remote access | The core is headless with a local API; remote = the same API over an authenticated, end-to-end-encrypted transport |
| Multi-user profiles | All stores namespaced by profile from day one; expansion is UX + enrollment (voice identification), not data-model surgery |
| Smart home & wearables | Plugins, by definition |
| Deeper RAG / knowledge base | ChromaDB collections per knowledge source; indexer plugins for user-approved folders/services |

Sequencing principle: expansions ship **behind feature flags**, prioritized by (1) user safety/privacy value, (2) requested demand, (3) maintenance cost — in that order.

---

## 14. Risks and Assumptions

### 14.1 Key assumptions (validated early, revisited at each phase gate)

| # | Assumption | Validation |
|---|---|---|
| A1 | Cartesia streaming STT/TTS latency + quality sustains natural conversation on real consumer networks | Phase 1 latency benchmarks on reference hardware/network |
| A2 | OpenAI tool-calling reliability is sufficient for plan generation with strict schemas | Eval suite with golden plans from MVP onward |
| A3 | A wake-word engine meeting accuracy targets is integrable on-device within CPU budget | Phase 1 spike, measured false-accept/false-reject rates |
| A4 | Python + asyncio sustains the full pipeline within latency budgets on mid-range hardware | Continuous performance tests from Phase 1 |
| A5 | ChromaDB performs within retrieval budgets at 1 M+ vectors | Synthetic-scale benchmark before V1 memory ships |
| A6 | Users will accept a permission-confirmation model if it is fast and proportionate | UX testing in MVP; confirmation friction metrics |

### 14.2 Top risks

| # | Risk | L | I | Mitigation |
|---|---|---|---|---|
| R1 | Cloud voice dependency: outage/latency makes Atlas feel broken | M | H | Graceful degraded mode; local fallback adapters prioritized on the roadmap; provider failover |
| R2 | AI plans harmful or wrong actions | M | Critical | Plan-before-act, deterministic verification, tiered permissions, staged deletes/undo, result validation, honest failure |
| R3 | Prompt injection via web/file/screen content | M | Critical | Untrusted-content rules (§9.6), privilege withdrawal, canary tests in CI |
| R4 | Wake-word false accepts destroy trust (TV, music) | H | H | On-device detection with confidence thresholds, secondary verification, self-audio veto; accuracy metrics tracked from MVP |
| R5 | Python real-time audio jitter | M | M | Isolated audio processing, ring buffers, native DSP libs; component-level replacement path preserved |
| R6 | Scope creep: "operating system companion" invites everything | H | H | This charter's scope (§3) + phased roadmap (§15) + plugin-first discipline: new ideas become plugins, not core |
| R7 | Vendor API churn (OpenAI/Cartesia breaking changes, pricing) | H | M | Adapters isolate blast radius; contract tests detect breakage; multi-provider strategy is charter-mandated |
| R8 | Privacy incident (audio/transcripts) | L | Critical | Local-first defaults, encryption at rest, no pre-wake capture, opt-in content-free telemetry, secret/PII log scrubbing |
| R9 | PyAutoGUI-based automation flakiness generates support burden | H | M | Semantic-first rule; PyAutoGUI paths logged and monitored; per-app plugins replace generic automation over time |
| R10 | Solo/small-team bus factor | M | M | This charter + ADRs + docs-as-code + 90 % tests: the project is legible to a new engineer without oral tradition |

---

## 15. High-Level Development Roadmap

Phases gate on quality bars, not dates. Indicative durations assume a small senior team. `main` stays releasable throughout; incomplete work lives behind feature flags.

### Phase 0 — Foundation (≈ 4–6 weeks)
Repo, uv + venv + CI (Ruff/mypy/pytest/coverage gate), core skeleton: event system, dependency injection, configuration (YAML/.env, validated), logging streams, interface definitions for AI/STT/TTS/storage, SQLite + ChromaDB bootstrap, packaging spike (PyInstaller builds a tray stub).
**Gate:** clean-machine setup → tests green in 3 steps; CI enforces all §8 automatable principles; ADR process live.

### Phase 1 — MVP: the conversational loop (≈ 8–10 weeks)
Voice pipeline (noise suppression, VAD, configurable wake words, Cartesia STT streaming), OpenAI adapter with tool calling, plan-before-act with the permission gateway (all three tiers + confirmations + audit log), Cartesia TTS streaming with barge-in, first capabilities (app launch, file search/open/move, window control, staged delete), conversation history, tray + minimal settings UI.
**Gate:** latency targets (§5) met on reference hardware; zero false wake activations in an extended media-noise soak; 100 % permission-path coverage; overall coverage ≥ 90 %.

### Phase 2 — V1: platform & memory (≈ 10–12 weeks)
Plugin SDK + isolation + lifecycle + plugin manager; long-term memory in ChromaDB (episodic/semantic/preferences, retrieval + update pipelines, user memory controls); multi-step workflows + scheduler + routines; Playwright browser automation; first integration plugins (email, calendar, weather, media); full dashboard, permission center, diagnostics; second AI provider adapter proves the abstraction.
**Gate:** third-party developer builds a plugin in ≤ 1 day from docs; provider swap via config verified by contract tests; workflow crash-resume proven.

### Phase 3 — V2: perception & bounded autonomy (≈ 12+ weeks)
Vision capabilities (EasyOCR + OpenCV screen analysis, screenshot understanding); semantic + visual GUI automation; multi-agent coordination at full depth; standing grants for unattended safe routines; local model support (Ollama/LM Studio adapters); local STT/TTS fallback adapters; marketplace groundwork (signing, updates).
**Gate:** prompt-injection canary suite green with vision enabled; autonomy security review passed; degraded offline mode demonstrably usable.

### Phase 4 — V3: reach (ongoing)
MSI installer + auto-update channel; mobile companion + remote access; multi-user profiles; Linux/macOS ports (platform adapters); smart home/wearable plugins; long-term learning and proactive suggestions.

---

### Ratification

This charter is the technical constitution of Atlas. Every pull request, design document, and dependency added to the project is expected to comply with it or carry an approved ADR explaining the exception.

*End of Project Charter & Technology Decisions Document — Atlas v1.0.*

