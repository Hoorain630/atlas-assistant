# Atlas — Software Design Specification (SDS)

**Product:** Atlas — Modular AI Operating System Companion for Windows
**Document type:** Software Design Specification / Engineering Blueprint
**Version:** 1.0 (Architecture Baseline)
**Date:** 2026-07-05
**Status:** Approved for Phase 0 development
**Audience:** Engineering team, plugin developers, security reviewers

---

## Table of Contents

1. [Executive Summary](#1-executive-summary)
2. [Product Vision](#2-product-vision)
3. [Functional Requirements](#3-functional-requirements)
4. [Non-Functional Requirements](#4-non-functional-requirements)
5. [High-Level Architecture](#5-high-level-architecture)
6. [Low-Level Architecture](#6-low-level-architecture)
7. [Complete Module Breakdown](#7-complete-module-breakdown)
8. [Multi-Agent Architecture](#8-multi-agent-architecture)
9. [Event-Driven Communication Model](#9-event-driven-communication-model)
10. [Audio Processing Pipeline](#10-audio-processing-pipeline)
11. [AI Reasoning Pipeline](#11-ai-reasoning-pipeline)
12. [Memory Architecture](#12-memory-architecture)
13. [Security & Permission Model](#13-security--permission-model)
14. [Plugin Framework](#14-plugin-framework)
15. [Windows Integration Design](#15-windows-integration-design)
16. [Vision System Design](#16-vision-system-design)
17. [Automation Framework](#17-automation-framework)
18. [Configuration System](#18-configuration-system)
19. [Logging & Monitoring](#19-logging--monitoring)
20. [User Interface Architecture](#20-user-interface-architecture)
21. [Folder Structure](#21-folder-structure)
22. [Data Flow Diagrams](#22-data-flow-diagrams)
23. [Sequence Diagrams](#23-sequence-diagrams)
24. [Design Patterns Used](#24-design-patterns-used)
25. [Technology Stack Recommendations](#25-technology-stack-recommendations)
26. [Testing Strategy](#26-testing-strategy)
27. [Risk Analysis](#27-risk-analysis)
28. [Scalability Strategy](#28-scalability-strategy)
29. [Development Roadmap](#29-development-roadmap)

---

## 1. Executive Summary

Atlas is a locally-installed, always-available AI operating system companion for Windows. It listens for a user-configurable wake word, converses naturally, remembers context across sessions, plans multi-step tasks, and executes them against the operating system, applications, and web services — always through an explicit permission and verification layer.

Atlas is **not** a chatbot with speech bolted on. It is an **agentic runtime**: a small, stable kernel (event bus, dependency-injection container, permission manager, plugin host, configuration, logging) around which every capability — voice, AI reasoning, memory, automation, vision, every application integration — is a replaceable module or plugin.

### Architectural thesis

Three decisions define the entire system; everything else follows from them:

1. **Hexagonal core.** The domain (intents, plans, tasks, memories, permissions) knows nothing about vendors. Whisper, Cartesia, Anthropic, OpenAI, Qdrant, and Win32 all live behind ports. Swapping any vendor is an adapter change, never an architectural change.
2. **Event bus as the only communication fabric.** Modules never call each other directly. They publish events, issue commands, and answer queries through a typed, prioritized, in-process bus bridged across process boundaries. This is what makes modules independently replaceable, testable, and crash-isolated.
3. **Nothing executes without a plan and a permission check.** User speech becomes an intent, the intent becomes a plan, every step of the plan carries a permission classification (SAFE / MODERATE / DANGEROUS), and the Permission Manager gates execution. Sensitive actions are journaled to an append-only, tamper-evident audit log.

### Delivery in one sentence

A multi-process Python core (real-time audio process, kernel process, sandboxed plugin hosts, agent workers) with a Tauri-based UI, shipping in three phases: **MVP** (voice loop + safe actions), **V1** (plugins, persistent memory, automations, permission UX), **V2+** (vision, multi-agent autonomy, marketplace, cross-platform).

---

## 2. Product Vision

### 2.1 Vision statement

> Atlas turns a Windows PC from a tool you operate into a colleague you talk to — one that hears you across the room, remembers how you like things done, plans before it acts, and never touches anything destructive without asking.

### 2.2 What Atlas is

- A **background presence**: starts with Windows, lives in the tray, listens continuously with on-device wake-word detection (no audio leaves the machine until the wake word fires).
- A **conversationalist**: streaming speech-to-text, natural turn-taking, interruption handling ("barge-in"), long multi-turn conversations with context carryover.
- An **operator**: opens and controls applications, manages files and windows, drives the browser, fills forms, runs workflows, schedules routines.
- A **learner**: builds a profile of the user's preferences, habits, vocabulary, and frequent commands; improves suggestions over time.
- A **platform**: every integration (Spotify, VS Code, Chrome, GitHub, Office, smart home…) is a plugin against a stable SDK, distributable through a future marketplace.

### 2.3 What Atlas is not

- Not a cloud service — the core runs locally; cloud AI providers are optional adapters.
- Not autonomous by default — autonomy is a capability the user grants per-domain, per-permission-level, and can revoke.
- Not a monolith — no feature may be implemented by reaching into another module's internals.

### 2.4 Guiding product principles

| Principle | Consequence in the design |
|---|---|
| Privacy by default | Wake word + VAD run on-device; raw audio is never persisted or transmitted pre-wake; telemetry is opt-in |
| Reversibility | Destructive actions are staged (recycle bin, undo journal) wherever the OS allows |
| Legibility | The user can always see what Atlas heard, planned, did, and why (dashboard + audit log) |
| Interruptibility | Any task can be cancelled mid-flight by voice ("Atlas, stop") or UI |
| Graceful degradation | Loss of network degrades to local STT/LLM/TTS fallbacks, never to a dead assistant |

### 2.5 Personas

- **Power user / developer** — wants scriptable workflows, coding help, deep app control, developer mode.
- **Professional** — email, calendar, documents, meeting prep; values confirmation dialogs and audit trails.
- **Accessibility user** — hands-free operation as a primary interface; latency and reliability targets are hard requirements, not niceties.
- **Plugin developer** — third party building on the SDK; needs sandbox guarantees, versioned APIs, and a test kit.

---

## 3. Functional Requirements

Requirements use MoSCoW priority (M = Must for MVP, S = Should for V1, C = Could for V2+). IDs are stable and referenced by tests and the roadmap.

### 3.1 Voice & audio

| ID | Requirement | Priority |
|---|---|---|
| FR-V-01 | Continuously capture microphone audio in a dedicated real-time process | M |
| FR-V-02 | Apply noise suppression (fan, keyboard, HVAC, music bleed) before detection stages | M |
| FR-V-03 | Voice Activity Detection gates all downstream processing; non-speech frames are dropped | M |
| FR-V-04 | Detect user-configurable wake words; support unlimited wake words per profile; add/remove without restart | M |
| FR-V-05 | Reject non-addressed speech: TV/media audio, background conversation, self-echo (Atlas's own TTS) | M |
| FR-V-06 | Streaming STT with partial transcripts (< 300 ms partial latency) | M |
| FR-V-07 | Barge-in: user speech interrupts Atlas's TTS playback and cancels/redirects the current response | S |
| FR-V-08 | Follow-up window: after a response, listen briefly without requiring the wake word again | S |
| FR-V-09 | Speaker identification to bind commands to the enrolled user (multi-user ready) | C |
| FR-V-10 | Push-to-talk and text input as full-fidelity alternatives to voice | M |

### 3.2 Conversation & AI

| ID | Requirement | Priority |
|---|---|---|
| FR-A-01 | Classify utterances into intents (command, question, chit-chat, correction, cancellation) | M |
| FR-A-02 | Produce an explicit plan (typed step graph) before any action executes | M |
| FR-A-03 | Multi-step reasoning with tool calling against registered capabilities | M |
| FR-A-04 | Maintain conversation context across turns and across app restarts | M |
| FR-A-05 | Verification layer validates plans against schemas, permissions, and sanity rules before execution | M |
| FR-A-06 | Validate results after execution and self-correct or report failure honestly | S |
| FR-A-07 | Interchangeable AI providers (OpenAI, Anthropic, Gemini, OpenRouter, Ollama, LM Studio, Azure) via one adapter interface | M |
| FR-A-08 | Per-task model routing (fast/cheap model for intent classification, strong model for planning) | S |
| FR-A-09 | Structured outputs (JSON schema) for all machine-consumed AI responses | M |
| FR-A-10 | Multi-agent delegation to specialized agents with a coordinating orchestrator | S |

### 3.3 Memory & learning

| ID | Requirement | Priority |
|---|---|---|
| FR-M-01 | Short-term working memory per conversation session | M |
| FR-M-02 | Persistent long-term memory: episodic, semantic, procedural, profile | S |
| FR-M-03 | Vector-based semantic retrieval (RAG) over memories and user documents | S |
| FR-M-04 | Automatic conversation summarization to control context size | S |
| FR-M-05 | Preference & habit learning (frequently used commands, phrasing, schedules) | S |
| FR-M-06 | User-controlled memory: view, edit, delete any memory; "forget that" voice command | M |
| FR-M-07 | Memory export/import for backup and machine migration | C |

### 3.4 Execution & automation

| ID | Requirement | Priority |
|---|---|---|
| FR-E-01 | File management: search, open, move, rename, delete (staged), organize | M |
| FR-E-02 | Application control: launch, close, focus, window arrangement | M |
| FR-E-03 | Browser control: navigate, search, extract, fill forms (via automation driver) | S |
| FR-E-04 | GUI automation fallback: UIA tree first, coordinates+vision last resort | S |
| FR-E-05 | Keyboard/mouse simulation behind the automation port | S |
| FR-E-06 | Clipboard read/write with history | S |
| FR-E-07 | Shell command execution (PowerShell/cmd) — always DANGEROUS class | S |
| FR-E-08 | Workflow engine: multi-step, resumable, compensating-action-aware workflows | S |
| FR-E-09 | Scheduler: time-, event-, and condition-triggered routines | S |
| FR-E-10 | Calendar and email integration via plugins | S |
| FR-E-11 | System notifications (toast) and notification center integration | M |

### 3.5 Security & permissions

| ID | Requirement | Priority |
|---|---|---|
| FR-S-01 | Every executable capability is registered with a permission class (SAFE / MODERATE / DANGEROUS) | M |
| FR-S-02 | SAFE executes silently; MODERATE requires single confirmation; DANGEROUS requires explicit, specific confirmation naming the target | M |
| FR-S-03 | Append-only, tamper-evident audit log for MODERATE and DANGEROUS actions | M |
| FR-S-04 | Per-plugin permission grants; plugins run sandboxed with least privilege | S |
| FR-S-05 | Secrets stored in OS credential vault (Windows Credential Manager / DPAPI), never in config files | M |
| FR-S-06 | Kill switch: global "stop everything" voice command and tray action | M |

### 3.6 Platform & extensibility

| ID | Requirement | Priority |
|---|---|---|
| FR-P-01 | Plugin system with discovery, dependency resolution, versioning, hot load/unload, health checks | S |
| FR-P-02 | Plugin SDK with typed manifest, capability declaration, and test harness | S |
| FR-P-03 | Vision: OCR, screenshot analysis, screen understanding (feature-flagged) | C |
| FR-P-04 | UI: tray, dashboard, settings, plugin manager, permission dialogs, history, diagnostics, developer mode | M(core)/S(full) |
| FR-P-05 | Configuration via layered YAML + env vars + OS vault, hot-reloadable where safe | M |

---

## 4. Non-Functional Requirements

All targets are measured on the reference machine: 4-core/8-thread x86-64, 16 GB RAM, SSD, Windows 11. Each NFR has an owner metric in the telemetry schema (§19) and a CI gate where automatable.

### 4.1 Performance

| NFR | Metric | Target | Ceiling (alert) |
|---|---|---|---|
| NFR-P-01 Startup to tray | Process start → tray icon responsive | ≤ 2 s | 4 s |
| NFR-P-02 Startup to listening | Process start → wake word active | ≤ 5 s | 10 s |
| NFR-P-03 Wake latency | End of wake word → earcon/listening state | ≤ 250 ms | 500 ms |
| NFR-P-04 STT partial latency | Speech frame → partial transcript | ≤ 300 ms | 600 ms |
| NFR-P-05 Voice round-trip (simple) | End of utterance → first TTS audio, SAFE query | ≤ 1.2 s (p50), ≤ 2.5 s (p95) | 4 s |
| NFR-P-06 Command execution (simple SAFE) | End of utterance → action performed | ≤ 1.5 s (p50) | 3 s |
| NFR-P-07 Idle CPU | Kernel + audio process, listening state | ≤ 3 % average | 6 % |
| NFR-P-08 Idle RAM | Core processes (excl. local LLM) | ≤ 400 MB | 700 MB |
| NFR-P-09 Plugin load | Manifest validation → healthy | ≤ 500 ms (in-proc), ≤ 2 s (out-of-proc) | 5 s |
| NFR-P-10 UI dashboard open | Tray click → interactive | ≤ 800 ms | 2 s |

### 4.2 Reliability & availability

| NFR | Metric | Target |
|---|---|---|
| NFR-R-01 Crash-free sessions | Sessions without kernel crash | ≥ 99.5 % |
| NFR-R-02 Component isolation | A crashing plugin or agent worker must never take down the kernel or audio process | 100 % (architectural guarantee, chaos-tested) |
| NFR-R-03 Recovery | Crashed subsystem auto-restart with backoff | ≤ 5 s to restored service |
| NFR-R-04 Wake word availability | Listening uptime while app runs | ≥ 99.9 % |
| NFR-R-05 Offline degradation | Network loss → local fallbacks engaged | ≤ 3 s failover, zero crashes |
| NFR-R-06 Data durability | Memory/audit writes are transactional; power loss loses at most the in-flight turn | WAL-backed stores |

### 4.3 Security

| NFR | Requirement |
|---|---|
| NFR-S-01 | 100 % of executions pass the Permission Manager — enforced structurally (only the Execution Gateway holds executor references) and verified by security tests |
| NFR-S-02 | Audit log is append-only with hash chaining; tampering is detectable |
| NFR-S-03 | Secrets never appear in config files, logs, crash dumps, or prompts |
| NFR-S-04 | Plugins run with least privilege; no plugin can access another plugin's data or undeclared capabilities |
| NFR-S-05 | All content originating from screen, web, files, or plugin output is treated as untrusted when placed into prompts (prompt-injection defenses, §13.7) |

### 4.4 Quality & evolvability

| NFR | Metric | Target |
|---|---|---|
| NFR-Q-01 Maintainability | Any single vendor adapter replaceable | ≤ 3 developer-days, zero domain changes |
| NFR-Q-02 Test coverage | Domain + application layers | ≥ 85 % line, 100 % of permission paths |
| NFR-Q-03 Extensibility | New plugin with 3 capabilities, by a third party using the SDK | ≤ 1 developer-day |
| NFR-Q-04 API stability | Plugin SDK follows SemVer; breaking changes only at major versions with a deprecation window | ≥ 1 minor version deprecation notice |
| NFR-Q-05 Scalability (local) | 50 installed plugins / 10 active conversations of history / 1 M memory vectors | No target regression > 10 % |

---

## 5. High-Level Architecture

### 5.1 Architectural style

Atlas combines four styles, each solving a specific problem:

| Style | Problem it solves here |
|---|---|
| **Hexagonal (Ports & Adapters)** | Vendor independence: AI providers, STT/TTS engines, vector DBs, OS APIs are all adapters behind domain-owned ports |
| **Event-Driven Architecture** | Decoupling and replaceability: modules communicate only via the bus; producers don't know consumers |
| **Microkernel (Plugin) Architecture** | Extensibility: a minimal stable kernel; all capabilities are plugins/modules loaded at runtime |
| **Multi-process supervision** | Fault isolation and real-time guarantees: audio never competes with LLM calls; a plugin crash never kills the kernel |

### 5.2 Layer model (Clean Architecture)

Dependencies point strictly inward. The domain layer imports nothing from outer layers.

```
┌────────────────────────────────────────────────────────────────────┐
│  INFRASTRUCTURE LAYER (adapters)                                   │
│  Whisper/Deepgram STT · Cartesia TTS · Anthropic/OpenAI/Ollama     │
│  Qdrant/LanceDB · SQLite · Win32/UIA/Playwright · Credential Vault │
├────────────────────────────────────────────────────────────────────┤
│  INTERFACE LAYER (driving adapters)                                │
│  Voice front-end · Tauri UI · CLI · Local REST/WS API · Hotkeys    │
├────────────────────────────────────────────────────────────────────┤
│  APPLICATION LAYER (use cases, orchestration)                      │
│  Conversation Manager · Planner · Agent Orchestrator · Workflow    │
│  Engine · Memory Pipelines · Permission Workflow · Plugin Manager  │
├────────────────────────────────────────────────────────────────────┤
│  DOMAIN LAYER (pure, no I/O, no framework imports)                 │
│  Intent · Plan · PlanStep · Task · Capability · PermissionClass    │
│  MemoryRecord · UserProfile · AgentSpec · WorkflowDefinition       │
│  Policies: permission classification rules, plan validation rules  │
└────────────────────────────────────────────────────────────────────┘
         Cross-cutting (kernel services, injected everywhere):
         Event Bus · DI Container · Config · Logging · Clock · Ids
```

### 5.3 Process topology

```
┌───────────────────────────── Windows Machine ─────────────────────────────┐
│                                                                           │
│  ┌─────────────────┐   audio events    ┌────────────────────────────────┐ │
│  │ ATLAS-AUDIO     │ ────────────────► │ ATLAS-KERNEL (supervisor)      │ │
│  │ (real-time,     │ ◄──────────────── │  · Event Bus (hub)             │ │
│  │  high priority) │   tts frames,     │  · DI container / registry     │ │
│  │ capture→NS→VAD→ │   mic control     │  · Conversation Manager        │ │
│  │ wake→STT client │                   │  · Planner / Orchestrator      │ │
│  └─────────────────┘                   │  · Permission Manager          │ │
│                                        │  · Memory Service              │ │
│  ┌─────────────────┐   bridged bus     │  · Execution Gateway           │ │
│  │ ATLAS-UI (Tauri)│ ◄───────────────► │  · Plugin Manager              │ │
│  │ tray, dashboard,│   (WS/named pipe) │  · Scheduler                   │ │
│  │ dialogs         │                   └───────┬────────────┬───────────┘ │
│  └─────────────────┘                           │            │             │
│                                          spawns/monitors    │             │
│  ┌──────────────────────┐  ┌──────────────────▼──┐  ┌───────▼──────────┐  │
│  │ ATLAS-PLUGINHOST #1  │  │ ATLAS-PLUGINHOST #2 │  │ ATLAS-WORKER pool│  │
│  │ (sandboxed: Spotify, │  │ (sandboxed: Browser │  │ (agent tasks,    │  │
│  │  Weather, …)         │  │  driver, Office, …) │  │  OCR, embedding) │  │
│  └──────────────────────┘  └─────────────────────┘  └──────────────────┘  │
└───────────────────────────────────────────────────────────────────────────┘
            │ outbound only, via provider adapters (TLS)
            ▼
   Cloud: AI providers · Cartesia TTS · optional cloud STT · plugin APIs
```

**Why multi-process:**
- **ATLAS-AUDIO** runs at above-normal priority with a small, fixed memory footprint. It must never block on an LLM call, disk write, or plugin misbehavior. It exposes exactly two responsibilities: produce audio events (wake detected, transcript partial/final, VAD state) and consume playback commands.
- **ATLAS-KERNEL** is the supervisor: owns the bus hub, all application services, and the lifecycle of every other process (spawn, health-check, restart with exponential backoff, crash-loop circuit breaker).
- **ATLAS-PLUGINHOST** processes isolate third-party code. Grouping is by trust tier and resource profile; a misbehaving plugin is killed and restarted without touching its host's siblings' state (state lives in the kernel).
- **ATLAS-WORKER** pool runs CPU-heavy or long-running tasks (embedding, OCR, file scans) so the kernel event loop stays responsive.
- **ATLAS-UI** is a separate Tauri process; the assistant is fully functional headless (UI crash ≠ assistant crash).

### 5.4 Top-level subsystem map

| Subsystem | One-line responsibility | Replaceable via |
|---|---|---|
| Voice Subsystem | Sound in → text in; text out → sound out | STT/TTS/WakeWord/VAD/NS ports |
| AI Subsystem | Text + context → validated plan / response | AIProvider port, prompt packs |
| Agent Layer | Specialized reasoning workers + orchestration | Agent registry (declarative specs) |
| Memory Subsystem | Store, summarize, retrieve everything Atlas knows | VectorStore/DocStore ports |
| Security Subsystem | Classify, gate, confirm, audit every action | Policy files + Permission port |
| Execution Subsystem | Perform actions on OS/apps/web | Capability registry (all plugins) |
| Plugin Framework | Discover, sandbox, run, supervise extensions | Plugin SDK contract |
| Automation Subsystem | Workflows, macros, schedules, routines | Workflow definitions (data, not code) |
| Vision Subsystem | Pixels → structured meaning | OCR/VLM ports (feature-flagged) |
| Platform Services | Bus, DI, config, logging, health, updates | Kernel — the only non-replaceable part, kept minimal |
| UI Subsystem | Human-visible surface | Local WS API (any client can implement) |

---

## 6. Low-Level Architecture

### 6.1 The kernel

The kernel is deliberately tiny — the part of Atlas that must not change often. It contains **no product features**.

| Kernel service | Responsibility | Key design points |
|---|---|---|
| **Service Registry / DI Container** | Constructor-injection of all services; binds ports to configured adapters at composition root | Single composition root per process; no service locator calls in business code; scopes: singleton, per-session, per-request |
| **Event Bus (hub)** | Typed pub/sub + command dispatch + query dispatch; cross-process bridging | §9 in full |
| **Lifecycle Manager** | Ordered startup/shutdown phases; dependency-aware (config → logging → bus → stores → services → plugins → audio → UI announce) | Each service implements Start/Stop/HealthCheck contract |
| **Process Supervisor** | Spawn/monitor child processes; heartbeats; restart policy | Exponential backoff, crash-loop breaker (3 crashes/60 s → degraded mode + user notification) |
| **Config Service** | Layered config resolution, validation, hot reload | §18 |
| **Logging Service** | Structured logging fan-out | §19 |
| **Clock / ID / Random providers** | Injectable time and identity | Makes every service deterministic under test |

### 6.2 Ports (domain-owned interfaces)

Every external dependency is reached only through one of these ports. Naming convention: `<Capability>Port` on the domain side, `<Vendor><Capability>Adapter` on the infrastructure side.

| Port | Implemented by (initial adapters) |
|---|---|
| `AudioInputPort` / `AudioOutputPort` | WASAPI capture/render adapter |
| `NoiseSuppressionPort` | RNNoise adapter, DeepFilterNet adapter |
| `VadPort` | Silero-VAD adapter, WebRTC-VAD adapter |
| `WakeWordPort` | openWakeWord adapter, Porcupine adapter |
| `SttPort` (streaming) | faster-whisper (local), Deepgram (cloud) |
| `TtsPort` (streaming) | **Cartesia adapter (primary)**, Piper (local fallback), ElevenLabs (optional) |
| `AiProviderPort` | Anthropic, OpenAI, Gemini, OpenRouter, Ollama, LM Studio, Azure OpenAI adapters |
| `EmbeddingPort` | Provider-native or local (bge/nomic) adapters |
| `VectorStorePort` | Qdrant (embedded/local server), LanceDB adapters |
| `DocumentStorePort` | SQLite adapter (WAL mode) |
| `SecretsPort` | Windows Credential Manager / DPAPI adapter |
| `FileSystemPort` | Win32/NTFS adapter (recycle-bin-aware delete) |
| `WindowManagementPort` | Win32/UIA adapter |
| `InputSimulationPort` | SendInput adapter |
| `BrowserAutomationPort` | Playwright adapter, extension-bridge adapter |
| `OcrPort` | Windows.Media.Ocr adapter, Tesseract adapter, VLM adapter |
| `SchedulerPort` | Internal scheduler + Windows Task Scheduler adapter |
| `NotificationPort` | WinRT toast adapter |

**Rule:** an adapter may depend on its vendor SDK and on domain types. It may never depend on another adapter or on application services. Cross-adapter needs are coordinated in the application layer.

### 6.3 Module contract

Every module (and plugin) satisfies the same contract, which is what makes hot-swap and supervision uniform:

- **Manifest**: identity, version (SemVer), declared capabilities, declared event subscriptions/publications, required permissions, config schema.
- **Lifecycle**: `initialize(context)` → `start()` → `stop()` → `dispose()`; must be idempotent and time-bounded (watchdog-enforced).
- **Health**: `health()` returns OK / DEGRADED / FAILING with detail; polled by the supervisor.
- **Isolation**: receives only its own scoped bus handle, scoped config view, scoped logger, and scoped storage namespace. There is no global object to grab.

### 6.4 Execution Gateway (structural enforcement of security)

The single most important low-level rule: **capability executors are registered only with the Execution Gateway**, and the gateway's execute path is: `resolve capability → classify permission → Permission Manager verdict → (confirm if needed) → pre-execution snapshot/undo prep → execute → result validation → audit → publish result`. No other component holds executor references — the Planner literally cannot execute anything; it can only emit plans. This turns the security policy from a convention into a structural property.

### 6.5 Concurrency model

- **Kernel**: single async event loop for orchestration; all I/O async; CPU-bound work delegated to the worker pool. No shared mutable state between services except through the bus and stores.
- **Audio process**: fixed pipeline of ring buffers between stages (capture → NS → VAD → wake/STT); real-time thread for capture, worker threads per stage; back-pressure by frame dropping at the oldest stage (never blocking capture).
- **Cancellation**: every bus message carries a `correlation_id`; a cancellation event for a correlation ID propagates to all in-flight work under it (LLM stream abort, TTS flush, workflow pause, plugin task cancel). "Atlas, stop" is a priority event that cancels the active correlation tree.
- **Timeouts**: every cross-boundary call has an explicit timeout budget derived from the voice-latency budget (§10.9).

---

## 7. Complete Module Breakdown

Each module lists: responsibility, key collaborators (via bus/ports only), and replacement strategy.

### 7.1 Voice modules (`atlas.voice`)

| Module | Responsibility | Notes |
|---|---|---|
| `audio-capture` | Device enumeration/selection, WASAPI capture, resampling to pipeline format (16 kHz mono PCM), device-change resilience | Publishes `audio.device.*` events |
| `noise-suppression` | Frame-level denoise | Pluggable model; can be disabled per-device |
| `vad` | Speech/non-speech gating; endpointing signals (speech-start, speech-end with hangover) | Feeds both wake stage and STT segmenter |
| `wake-word` | Multi-model wake detection; runtime add/remove of wake words; per-word sensitivity | Custom words via trainable open model + phonetic fallback |
| `echo-guard` | Self-echo rejection: correlates mic input with Atlas's own TTS output (AEC + fingerprint of outgoing audio) | Critical for barge-in without self-triggering |
| `stt-streamer` | Streams post-wake audio to `SttPort`; emits partial/final transcripts; handles endpointing and re-prompts | Local/cloud failover per config |
| `speech-session` | State machine: IDLE → WAKE → LISTENING → THINKING → SPEAKING → FOLLOW-UP; owns earcons and mic-state truth | The one place that knows "is Atlas listening" |
| `tts-output` | Sentence-chunked streaming synthesis via `TtsPort` (Cartesia), playback queue, ducking, barge-in flush | §10.8 |

### 7.2 AI modules (`atlas.ai`)

| Module | Responsibility |
|---|---|
| `intent-recognizer` | Fast classification of final transcripts: {command, question, chat, correction, cancel, confirmation-reply} + slot extraction; small/fast model or local classifier |
| `conversation-manager` | Turn lifecycle, dialogue state, follow-up windows, clarification questions, response routing (voice vs UI) |
| `context-manager` | Assembles the model context per call: system prompt, persona, relevant memories, screen context (if granted), tool schemas, budget-aware truncation |
| `prompt-manager` | Versioned prompt templates ("prompt packs") per provider/model; A/B-able; stored as data, hot-reloadable |
| `planner` | Intent → typed Plan (DAG of PlanSteps, each bound to a declared capability + permission class + expected outcome) |
| `reasoning-engine` | ReAct-style loop for steps requiring iterative thought; bounded iterations; emits reasoning traces to logs |
| `tool-calling-engine` | Translates capability registry into provider tool schemas; parses/validates tool call responses; retries malformed output with repair prompts |
| `verification-layer` | Pre-flight plan validation: schema validity, capability existence, permission pre-classification, resource sanity (paths exist, app installed), destructive-scope checks (e.g., wildcard delete guards) |
| `response-generator` | Converts results into user-appropriate language; controls verbosity per user preference; SSML-ish markup for TTS prosody |
| `provider-router` | Chooses adapter+model per task class (intent vs planning vs chat vs vision); cost/latency policies; failover chains |

### 7.3 Memory modules (`atlas.memory`) — detailed in §12

`session-store`, `episodic-store`, `semantic-store`, `profile-store`, `summarizer`, `retrieval-pipeline`, `update-pipeline`, `forgetting-policy`.

### 7.4 Security modules (`atlas.security`) — detailed in §13

`permission-manager`, `policy-engine`, `confirmation-service`, `audit-log`, `secrets-service`, `sandbox-broker`, `injection-guard`.

### 7.5 Execution modules (`atlas.execution`)

`capability-registry`, `execution-gateway`, `result-validator`, `undo-journal`, plus the Windows integration modules of §15 (which register their capabilities here).

### 7.6 Platform modules (`atlas.platform`)

`event-bus`, `di-container`, `lifecycle`, `supervisor`, `config`, `logging`, `health`, `updater`, `crash-reporter`.

### 7.7 Plugin framework (`atlas.plugins`) — §14

`discovery`, `manifest-validator`, `dependency-resolver`, `plugin-host-manager`, `sdk`, `marketplace-client (future)`.

### 7.8 Automation modules (`atlas.automation`) — §17

`workflow-engine`, `macro-engine`, `scheduler`, `routine-manager`, `goal-manager`, `automation-planner`.

### 7.9 Vision modules (`atlas.vision`) — §16

`screen-capture`, `ocr`, `screen-parser`, `screenshot-analyzer`, `image-understanding`, `webcam (future)`.

### 7.10 UI modules (`atlas.ui`) — §20

Tray, dashboard, settings, plugin manager, history, diagnostics, permission dialogs, developer mode — all thin clients of the local WS API.

---

## 8. Multi-Agent Architecture

### 8.1 Philosophy

Atlas is not "one big prompt." It is a **small society of specialized agents** coordinated by an orchestrator. Specialization buys: smaller/cheaper models per role, narrower tool surfaces (least privilege at the AI level), independent evaluation per agent, and parallelism.

An **agent** = declarative spec (`AgentSpec`): role prompt pack + allowed capability subset + model routing policy + memory access scope + output schema. Agents are *data + a shared runtime*, not bespoke code — adding an agent is writing a spec, not a module.

### 8.2 Agent roster

| Agent | Role | Capability scope | Typical model class |
|---|---|---|---|
| **Orchestrator (Planner Agent)** | Decompose intent into plan; delegate steps; own the task tree | None (cannot execute) | Strong reasoning model |
| **Reasoning Agent** | Deep analysis steps, ambiguity resolution, result interpretation | None | Strong model |
| **Memory Agent** | Decide what to remember/forget; write summaries; answer "what do you know about X" | Memory pipelines only | Small model |
| **Automation Agent** | Translate plan steps into concrete capability invocations; GUI automation strategy | OS capabilities (via gateway) | Mid model |
| **Research Agent** | Web search, page reading, synthesis with citations | Browser/search capabilities (read-only) | Mid model |
| **Vision Agent** | OCR/screen/image interpretation | Vision capabilities | VLM |
| **File Agent** | File search, organization plans, batch operations | Filesystem capabilities | Mid model |
| **Browser Agent** | Multi-step web tasks (forms, flows) | Browser automation | Mid model |
| **Coding Agent** | Code generation/explanation, dev-tool control | VS Code/terminal capabilities (dev-mode gated) | Strong model |
| **System Agent** | Windows settings, power, processes, diagnostics | System capabilities (mostly MODERATE/DANGEROUS) | Mid model |
| **Scheduler Agent** | Turn "every morning…" into routine definitions; manage reminders | Scheduler capabilities | Small model |

### 8.3 Coordination model

- **Delegation, not conversation.** The Orchestrator owns a **task tree**. Each delegation is a typed `TaskAssignment` command on the bus (`agent.task.assign`) carrying: task spec, input contract, output schema, budget (tokens/time/cost), and parent correlation ID. Agents return `TaskResult` (success + payload | failure + reason | needs-input).
- **Blackboard context.** Agents share state only through the **Task Context Store** (a blackboard keyed by task-tree ID): intermediate artifacts, retrieved memories, screen snapshots. No agent-to-agent private channels — everything is observable and auditable.
- **Contract-net for capability matching.** When the Orchestrator has a step with no obvious owner, it queries the **Agent Registry** (`query.agents.capable_of`) which matches step requirements against agent specs.
- **Escalation & arbitration.** Agents cannot expand their own scope. If a step needs a capability outside the assigned agent's scope, the agent returns `needs-escalation`; only the Orchestrator can re-plan, and only the Permission Manager can approve the resulting execution.
- **Concurrency.** Independent branches of the task tree run in parallel on the worker pool, bounded by a global budget manager (max concurrent LLM calls, cost ceiling per task, per-provider rate limits).
- **Failure semantics.** Agent timeout/failure → Orchestrator retry policy (retry same agent, retry with stronger model, re-plan, or surface to user). Partial results are preserved on the blackboard for re-planning.

### 8.4 Guardrails on autonomy

- Every agent-invoked execution still passes the Execution Gateway — agents get *no* bypass.
- Task trees have depth and fan-out limits; recursive self-delegation is capped.
- The full task tree (assignments, reasoning summaries, results) is persisted per task for the dashboard's "why did you do that?" view (FR legibility principle).
- Autonomous (unattended) execution is a per-routine grant: the user marks a specific workflow as "run without me," bounded to SAFE+enumerated MODERATE capabilities. DANGEROUS is never autonomous.

---

## 9. Event-Driven Communication Model

### 9.1 Message taxonomy

The bus carries three distinct message kinds — conflating them is a classic failure mode, so they have separate dispatch semantics:

| Kind | Semantics | Cardinality | Example |
|---|---|---|---|
| **Event** | "Something happened" — immutable fact, past tense | 1 publisher → N subscribers, fire-and-forget | `audio.wakeword.detected` |
| **Command** | "Do this" — imperative, exactly one handler, acknowledged | 1 sender → 1 handler, ack/nack | `execution.capability.invoke` |
| **Query** | "Tell me" — request/response, no side effects | 1 sender → 1 handler, typed response | `memory.retrieve.relevant` |

### 9.2 Message envelope

Every message shares one envelope schema:

```
Envelope:
  id: ULID                      # unique, time-sortable
  type: string                  # namespaced, e.g. "conversation.turn.completed"
  kind: event | command | query
  timestamp: ISO-8601 UTC
  source: module identity        # e.g. "voice.speech-session"
  correlation_id: ULID           # groups one user interaction / task tree
  causation_id: ULID             # the message that caused this one
  priority: critical | high | normal | low
  session_id / user_id: optional scoping
  ttl_ms: optional expiry (stale events are dropped, e.g. old partial transcripts)
  payload: typed body, versioned schema (payload_version)
```

`correlation_id` + `causation_id` give a full causal chain for any interaction — this powers the audit log, the diagnostics timeline, and cancellation propagation.

### 9.3 Topic namespace (excerpt)

```
audio.device.{connected|lost|switched}
audio.vad.{speech_started|speech_ended}
audio.wakeword.detected
stt.transcript.{partial|final}
conversation.turn.{started|completed}
conversation.response.{chunk|completed}
intent.recognized
plan.{created|validated|rejected|step_started|step_completed|completed|failed}
agent.task.{assign|progress|result|escalation}
permission.{check_requested|granted|denied|confirmation_required|confirmed|refused}
execution.{started|succeeded|failed|cancelled|undo_available}
memory.{written|retrieved|summarized|forgotten}
plugin.{discovered|loaded|unloaded|health_changed|crashed}
workflow.{triggered|step|paused|resumed|completed|failed|compensated}
system.{startup|shutdown|degraded|error}
cancel.requested            # priority: critical
```

### 9.4 Dispatch semantics

- **Priorities.** Four priority lanes; `critical` (cancellation, kill switch, permission denials) preempts queued work. Audio-path events bypass the general queue via a dedicated fast lane between the audio process and the speech-session module.
- **Subscriptions.** Declarative in the module manifest (auditable: the plugin manager can show exactly who listens to what). Wildcard subscriptions (`plugin.*`) allowed for platform services only.
- **Cross-process bridging.** The kernel hosts the hub; child processes connect over named pipes (local) with the same envelope, serialized via MessagePack. Topic-level ACL per process: a plugin host only receives topics its plugins declared, and can only publish into its granted namespace (`plugin.<id>.*` plus replies).
- **Delivery guarantees.** In-process: at-least-once with idempotency keys for commands; events are best-effort but ordered per topic. Durable topics (audit, workflow state transitions) are journaled to the outbox table before publish (transactional outbox), so a crash never loses an audit record.
- **Error events.** A handler exception produces `system.error` with the failed envelope attached; after N failures the envelope moves to the **dead-letter store**, visible in diagnostics, replayable in developer mode.
- **Retry strategy.** Commands: exponential backoff with jitter (100 ms → 5 s, max 4 attempts), only for idempotent-marked handlers; non-idempotent failures go straight to dead-letter + user-visible error. Queries: single retry then fallback/default. External calls (providers) have their own per-adapter retry policy (respecting provider rate-limit headers).
- **Cancellation.** `cancel.requested {correlation_id}` fans out on the critical lane; every long-running handler checks a cancellation token derived from the correlation tree. TTS flush and LLM stream aborts happen within 100 ms.
- **Back-pressure.** Bounded queues per subscriber; slow subscribers get `low`-priority events coalesced or dropped-with-count (e.g., transcript partials), never unbounded buffering.

---

## 10. Audio Processing Pipeline

The full path, stage by stage. Stages 1–5 live in the ATLAS-AUDIO process; stages 6–12 in the kernel; stage 13–14 back in the audio process.

```
Mic → NS → VAD → WakeWord → Streaming STT → Intent → Planner → Reasoning
 → Verification → Permission → Execution → Result Validation → Memory Update
 → Cartesia TTS → Speaker
```

### 10.1 Microphone capture
WASAPI shared-mode capture from the configured device (auto-fallback to default device on loss, with `audio.device.lost` event and user notification). Audio is normalized to 16 kHz/16-bit mono frames (10–30 ms). A short ring buffer (~2 s) is kept in memory only — this "pre-roll" lets STT include the beginning of speech that overlapped the wake word. **Nothing is written to disk; nothing leaves the process before wake confirmation.**

### 10.2 Noise suppression
A learned denoiser (RNNoise-class, upgradeable to DeepFilterNet via the port) removes stationary and semi-stationary noise: fans, HVAC, keyboard transients, distant music. It runs on every frame — cheap (< 1 % CPU) — and materially improves both VAD and wake-word precision. Suppression strength is per-device configurable; a "music mode" profile lowers aggressiveness to avoid speech artifacts.

### 10.3 Voice Activity Detection
Silero-VAD (small neural VAD) classifies each frame speech/non-speech with hysteresis (attack/hangover windows) to avoid choppy segmentation. Purpose: (a) power — wake-word inference runs only on speech frames, keeping idle CPU ≤ 3 %; (b) endpointing — `speech_ended` (plus a configurable silence hangover, default 700 ms) tells STT the utterance is complete.

### 10.4 Wake word detection
An ensemble detector evaluates all enrolled wake words in parallel (openWakeWord-class open models; Porcupine adapter as commercial alternative). Users add unlimited wake words; each has independent sensitivity. Custom words are supported via few-shot enrollment (user records ~5 samples; embedding-matcher fallback until a fine-tuned mini-model is trained in the background).
**False-accept defenses (the "ignore the TV" problem):**
- **Echo guard**: acoustic echo cancellation against Atlas's own output plus loopback fingerprinting of *all* system audio output — if the detected audio matches what the PC itself is playing (TV app, music, videos), the detection is vetoed.
- **Second-stage verifier**: a slightly larger model re-scores the wake segment before the pipeline opens, cutting false accepts by an order of magnitude at ~50 ms cost.
- **(V2) Speaker verification**: enrolled-voice match required in multi-person environments if enabled.
On confirmed wake: earcon + `audio.wakeword.detected` + pre-roll attached + state → LISTENING.

### 10.5 Streaming Speech-to-Text
Post-wake audio streams to the active `SttPort` adapter. Local default: faster-whisper (small/int8) for privacy and offline; cloud option: Deepgram/whisper-API for lower WER, chosen per config with automatic failover. Partial transcripts publish continuously (`stt.transcript.partial`, TTL'd so stale partials die); the UI shows live text. Endpointing (VAD silence, max-utterance timeout, or explicit "…please" patterns) triggers `stt.transcript.final`. **Addressed-speech filter**: between wake and endpoint, if VAD says the speech stopped being directed (long pause then unrelated far-field conversation), the session times out gracefully rather than transcribing the room.

### 10.6 Intent recognition
The final transcript hits the `intent-recognizer` (fast path: local classifier or small LLM, ~100–300 ms). Output: intent class, confidence, slots (entities: app names, file names, dates), and conversational vs actionable routing. Low-confidence → clarification question instead of guessing. Corrections ("no, the *other* file") and cancellations short-circuit here without full planning.

### 10.7 Planner → Reasoning → Verification → Permission → Execution → Result validation
Covered in depth in §11 and §13. Summary of the contract at this boundary: the voice pipeline delivers `(intent, transcript, session context)`; everything after is modality-independent — a typed command from the UI or API enters the identical path. Voice is an input adapter, not a special citizen.

### 10.8 Memory update → TTS → Speaker
After execution, the memory update pipeline (§12.6) records the episode asynchronously (never blocks the response). The `response-generator` produces text shaped for speech (short sentences, numbers verbalized) and streams it **sentence-by-sentence** to the Cartesia adapter (`TtsPort`), which streams audio chunks back; playback begins on the first chunk — this overlap is what achieves ≤ 1.2 s perceived latency. The playback queue supports ducking (lower system media volume while speaking, restore after) and **barge-in**: if the echo-guarded VAD detects user speech during playback, playback flushes within 100 ms, the current response's correlation tree is cancelled, and the pipeline re-enters LISTENING.

### 10.9 Latency budget (p50 targets, simple query)

| Stage | Budget |
|---|---|
| Endpoint detection (silence hangover) | 700 ms (perceived as natural pause, overlaps nothing) |
| Final STT | 150 ms |
| Intent recognition | 200 ms |
| Context assembly + first LLM token | 600 ms |
| First sentence complete + TTS first audio | 250 ms |
| **End of speech → first audio** | **≈ 1.2 s** |

---

## 11. AI Reasoning Pipeline

### 11.1 Principle: no reflexes

Atlas never maps text → action directly. Every actionable request passes: **Intent → Context → Plan → Verify → Permit → Execute → Validate → Learn.** For pure conversation (no action), the pipeline short-circuits after intent into the conversational path — but even "answer a question using the web" is a plan (with a SAFE search step).

### 11.2 Pipeline stages

1. **Intent recognition** (§10.6) — what kind of request is this?
2. **Context assembly** (`context-manager`) — build the model call: persona + user profile digest + relevant memories (retrieval pipeline, §12.5) + conversation window + active-screen summary (only if screen permission granted) + tool schemas filtered to the relevant capability subset. Token-budgeted with priority eviction (tools > task context > memories > older history).
3. **Planning** (`planner` / Orchestrator Agent) — produce a typed **Plan**: a DAG of `PlanStep`s. Each step declares: capability ID, arguments (schema-validated), expected outcome, permission class (pre-computed from the capability registry), failure policy (retry / re-plan / abort / ask-user), and optional compensating step. Single-step plans are the common fast path.
4. **Reasoning** (`reasoning-engine`) — for steps flagged `requires_reasoning` (ambiguity, analysis, synthesis), a bounded ReAct loop runs with read-only tools. Reasoning can *revise the plan* (back to verification) but never execute.
5. **Verification layer** — deterministic, non-AI checks: plan schema validity; all capabilities exist and are healthy; argument sanity (paths resolve, app installed, date parseable); destructive-scope guards (e.g., delete targeting > N files or any path outside user folders escalates class); budget checks; loop/recursion caps. Invalid → one repair round-trip to the planner, then fail honestly.
6. **Permission gating** (§13) — per step, at execution time (not plan time), because context can change.
7. **Execution** via the Execution Gateway; steps run respecting DAG order and parallelism limits; progress events stream to UI/voice ("working on it…" for > 3 s tasks).
8. **Result validation** (`result-validator`) — postcondition checks declared by the capability (file exists at destination, window is focused, email in Sent). Mismatch → failure policy: bounded self-correction (one re-plan with the failure evidence) or honest failure report. **Atlas never claims success it didn't verify.**
9. **Memory update** (§12.6) + response generation (§10.8).

### 11.3 Provider abstraction

`AiProviderPort` is a single streaming interface: `complete(request) → stream of {text_delta | tool_call | usage | stop}` with request fields for messages, tools (JSON schema), response-format, and generation params. Adapters normalize each vendor's protocol (Anthropic tool-use blocks, OpenAI function calls, Gemini, OpenRouter passthrough, Ollama/LM Studio local HTTP, Azure). Capabilities matrix per model (context length, tool support, vision, JSON mode) lives in `models.yaml`; the `provider-router` consults it plus policy (cost ceiling, privacy = local-only mode, latency class) to pick the model per call. **Failover chain**: primary → secondary → local, with circuit breakers per provider. Switching providers = editing config; adding a provider = writing one adapter.

### 11.4 Prompt management

Prompts are versioned data ("prompt packs") under `prompts/`, per agent role, with per-provider dialect overlays. Every prompt render is logged (hash + variables) so any historical behavior is reproducible. Prompt changes ship through the same eval gate as code (§26.6).

---

## 12. Memory Architecture

### 12.1 Memory taxonomy

| Store | Contents | Backing | Lifetime |
|---|---|---|---|
| **Working memory** | Current turn: transcript, intent, plan, blackboard | In-process | Turn/task |
| **Short-term (session)** | Conversation window, recent results, session state | In-memory + SQLite snapshot | Session (survives restart) |
| **Conversation history** | Full transcripts of all conversations | SQLite (FTS-indexed) | Until user deletes |
| **Episodic memory** | "What happened": completed tasks, outcomes, corrections, notable events — timestamped episodes | SQLite + embedded in vector store | Decay policy |
| **Semantic memory** | "What is true": distilled facts about the user's world ("client X's server is Hetzner", "the tax folder is D:\Finance") | Vector store + fact table | Until contradicted/deleted |
| **Procedural memory** | "How to do it": learned multi-step recipes, successful GUI paths, workflow refinements | Workflow/macro definitions store | Versioned |
| **User profile** | Identity, preferences (verbosity, humor, units, working hours), habits, frequent commands, per-plugin settings | Structured SQLite tables | Explicitly managed |
| **Summaries** | Rolling conversation summaries, daily digests | SQLite + vector store | Rolling |

Vector store: Qdrant (local, embedded mode) behind `VectorStorePort`; embeddings via `EmbeddingPort` (local model by default for privacy). All stores are namespaced per user profile (multi-user ready) and encrypted at rest (SQLCipher / DPAPI-wrapped keys).

### 12.2 Memory flow through the system

```
                    ┌─────────────── every turn ───────────────┐
 transcript/intent ─►  RETRIEVAL PIPELINE ─► context-manager ─► LLM
                    └───────────────────────────────────────────┘
 turn result ──► UPDATE PIPELINE (async) ──► stores
 session end ──► SUMMARIZER ──► summaries + semantic extraction
 nightly ──► CONSOLIDATION (Memory Agent): dedupe, promote, decay, re-index
```

### 12.3 Retrieval pipeline (read path)

1. **Query formation** — from the current intent + recent turns (not the raw transcript alone).
2. **Hybrid search** — vector similarity + BM25 keyword (FTS5) + structured lookups (profile fields, recency-boosted episodes) run in parallel.
3. **Fusion & rerank** — reciprocal-rank fusion, then a lightweight reranker; recency and importance weights.
4. **Budget & pack** — top-k trimmed to the context-manager's memory token budget, each item tagged with source + timestamp (so the model can cite "you told me on June 3rd…").

Target: full retrieval ≤ 150 ms p50 at 1 M vectors (NFR-Q-05).

### 12.4 Update pipeline (write path)

Runs async after each turn (never blocks the response):
1. **Capture** — episode record (intent, plan, outcome, duration, corrections).
2. **Salience scoring** — Memory Agent decides what's worth long-term storage (explicit "remember this" = max salience; corrections and preferences high; small talk low).
3. **Extraction** — semantic facts and preference signals distilled to atomic statements with provenance.
4. **Contradiction check** — new fact vs. existing (vector + key match); contradictions update-with-history rather than duplicate.
5. **Write + embed + index**; `memory.written` event for UI transparency.

### 12.5 Learning user preferences

Preference signals: explicit statements, corrections ("shorter answers"), repeated behaviors (opens Spotify every morning → suggest a routine), confirmation/refusal patterns per permission class. Signals accumulate into the profile with confidence scores; low-confidence inferences are *suggested* to the user before being applied ("You usually say 'brief mode' in the morning — want that as default?"). Everything learned is inspectable and deletable in the dashboard (FR-M-06).

### 12.6 Forgetting & governance

- Decay: episodic memories lose retrieval weight over time unless reinforced; below threshold → archived, then purged per retention config.
- "Forget that" / "forget everything about X": immediate tombstone + vector deletion + audit entry.
- RAG over user documents is an explicit opt-in per folder (indexer plugin), never automatic.

---

## 13. Security & Permission Model

### 13.1 Threat model (what we defend against)

1. **Over-eager AI** — model hallucinates a destructive action. → Plans, verification, permission gates, undo.
2. **Prompt injection** — malicious content on a web page / file / email steers the agent. → §13.7.
3. **Malicious/compromised plugin** — sandbox, least privilege, capability ACLs.
4. **Unauthorized speaker** — someone else commands the PC. → Confirmation for sensitive classes; V2 speaker verification.
5. **Local attacker/tampering** — encrypted stores, vaulted secrets, hash-chained audit log.

### 13.2 Permission classes

Classification is **declared by each capability in the registry** (not decided by the AI) and can only be escalated, never downgraded, by policy rules.

| Class | Examples | Gate |
|---|---|---|
| **SAFE** | Open app, read file metadata/content in user folders, web search, answer questions, take screenshot (if screen permission on), read calendar | None — execute + log (lightweight) |
| **MODERATE** | Move/rename files, close apps, send email, create calendar events, clipboard write, form fill | **Single confirmation** (voice yes / dialog), rate-limited; per-capability "always allow" opt-in available to the user |
| **DANGEROUS** | Delete files/folders, empty recycle bin, shutdown/restart, PowerShell/cmd, registry edits, install/uninstall, admin elevation, payment actions | **Explicit specific confirmation** naming exact targets ("Delete 3 files from D:\Old — say 'confirm delete' "), no always-allow, cooldown on repeats, full audit |

**Policy engine** escalators (examples): any path outside the user profile → +1 class; batch > 25 files → +1; any action while screen is locked → deny; shell command containing elevation → DANGEROUS regardless of wrapper.

### 13.3 Permission Manager flow

```
PlanStep ─► classify (registry + policy escalators)
        ─► SAFE ────────────────► allow
        ─► MODERATE ─► standing grant? ─yes─► allow (audited)
        │                       └no─► confirm (voice/dialog) ─► allow/deny
        ─► DANGEROUS ─► specific confirmation w/ named targets, 10 s timeout
                        default = DENY on timeout/ambiguity ─► allow/deny
All outcomes ─► audit log ─► execution gateway proceeds or aborts branch
```

Confirmations are **bound to the exact step arguments** (hash) — a confirmed plan step cannot be mutated after confirmation (TOCTOU defense). Multi-step plans present dangerous steps up front where predictable ("this will end by emptying the recycle bin — okay?").

### 13.4 Audit log

Append-only journal (dedicated SQLite DB, WAL, transactional-outbox fed): `{ulid, timestamp, correlation_id, actor (user|agent|routine), capability, arguments (secret-scrubbed), classification, verdict, confirmation transcript/hash, result, undo ref}`. Each record carries `prev_hash` → hash chain; a verification job detects truncation/tampering. Viewable/filterable in the dashboard; exportable; retention configurable (default 180 days).

### 13.5 Undo journal

Before MODERATE/DANGEROUS file mutations: capture undo data (recycle-bin delete instead of hard delete; pre-move path map; registry value snapshot). "Atlas, undo that" resolves the last undoable action via the journal. Not all actions are undoable (sent email) — the confirmation dialog states undoability explicitly.

### 13.6 Plugin security

- Out-of-proc hosts run as restricted processes (job objects: CPU/memory caps, no network unless declared, filesystem broker instead of direct FS access).
- Capability ACL: a plugin can invoke only capabilities it declared and was granted at install; grants are revocable in the plugin manager.
- Secrets: plugins never see raw credentials; the secrets service performs authenticated calls on their behalf where feasible (broker pattern) or hands short-lived tokens.
- Marketplace (future): signed packages, static manifest review, staged rollout, kill-list.

### 13.7 Prompt-injection defenses

- **Provenance tagging**: every context block is labeled trusted (user voice, config) vs untrusted (web, file contents, OCR, plugin output). Untrusted blocks are wrapped with explicit non-instruction framing in prompts.
- **Privilege drop**: while untrusted content is in context, the tool surface is narrowed (no DANGEROUS-class tools offered to the model at all in that call).
- **Action-source rule**: a plan step created *after* untrusted content entered context and targeting a sensitive capability triggers policy escalation (+1 class) and shows the user *why* ("this instruction originated from the web page").
- Injection canary tests in CI (§26.5).

---

## 14. Plugin Framework

### 14.1 Plugin = the unit of capability

Everything user-facing that isn't the kernel is a plugin — including first-party features (file management, browser control) which ship as **bundled plugins** using the exact same SDK as third parties. This keeps the SDK honest: if first-party can't do it through the SDK, the SDK is incomplete.

### 14.2 Manifest (declarative contract)

`plugin.yaml` declares: `id` (reverse-DNS), `version` (SemVer), `sdk_version` range, display metadata, `capabilities[]` (each: name, description-for-LLM, argument JSON schema, permission class, postconditions, idempotency flag), `subscriptions[]` / `publications[]` (bus topics), `permissions[]` (host permissions: network hosts, FS scopes, secrets keys), `dependencies[]` (other plugins + version ranges), `config_schema`, `health` endpoint spec, `host` (in-proc | out-of-proc | required-isolation).

### 14.3 Lifecycle

```
DISCOVERED (dir scan / marketplace)
  → VALIDATED (manifest schema, signature, SDK compat)
  → RESOLVED (dependency graph — topological order, version-conflict detection)
  → PERMISSIONED (user grants host permissions on first load)
  → LOADED (host process assigned/spawned; sandbox applied; initialize())
  → ACTIVE (capabilities registered with the Execution Gateway;
            subscriptions live; health checks passing)
  ⇄ DEGRADED (health failing → capabilities de-registered from planner
              visibility; auto-recovery attempts)
  → UNLOADING (drain in-flight work with timeout → stop() → deregister)
  → UNLOADED / QUARANTINED (crash-loop or security violation)
```

- **Hot load/unload**: capability registration is dynamic; the planner's tool surface updates immediately. Versioned handles ensure in-flight invocations complete against the old version while new invocations get the new one (blue/green within one host).
- **Automatic discovery**: watched plugin directories + `plugin.discovered` events; dev mode adds live-reload on file change.
- **Health**: liveness (process/heartbeat), readiness (dependencies reachable — e.g., Spotify plugin can reach its API), and self-reported quality (error rates). Health drives visibility: unhealthy plugins vanish from the planner's tool schemas so the AI never plans against a dead capability.
- **Isolation tiers**: `trusted-inproc` (first-party, perf-critical) → `default-outproc` (shared sandboxed host) → `isolated` (dedicated process, strictest job-object limits). Tier is the *maximum* of what the manifest requests and what policy requires for the plugin's origin.

### 14.4 SDK surface (what a plugin sees)

Scoped bus handle (declared topics only) · capability registration API · scoped config view + settings-UI schema · scoped logger · scoped key-value + file storage namespace · secrets broker · localization helper · test harness (fake bus, fake gateway, golden-manifest tests). Nothing else — no direct FS/network/OS handles in out-of-proc tiers.

### 14.5 Marketplace readiness (V2)

Registry index with signed packages; install = download → signature verify → staged manifest review → permission consent screen → LOADED. Update channels (stable/beta), automatic updates with rollback on failed health, developer publishing pipeline with automated SDK-conformance checks.

---

## 15. Windows Integration Design

All modules below are bundled plugins registering capabilities with permission classes. Each lists its responsibility and its port/adapter basis.

| Module | Responsibilities | Notes / classes |
|---|---|---|
| **File Management** | Search (indexed), open, read, create, move, rename, delete, organize-by-rule, watch folders | Read=SAFE, move/rename=MODERATE, delete=DANGEROUS (recycle-bin staged, undo journal) |
| **Application Launcher** | Enumerate installed apps (Start Menu, UWP, PATH), fuzzy-name resolution ("open photoshop"), launch with args, recent-app model | SAFE; resolution table feeds the intent slot-filler |
| **Window Management** | Enumerate/focus/move/resize/minimize/snap windows, virtual desktops, multi-monitor layouts ("put chrome left, code right") | SAFE/MODERATE(close) via UIA + Win32 |
| **Clipboard** | Read, write, typed history (text/image/files), pinned snippets | Read=SAFE (permission-toggle), write=MODERATE; history encrypted, size-capped |
| **Power Management** | Sleep, shutdown, restart, lock, display off, power-plan switch | Lock=SAFE; sleep=MODERATE; shutdown/restart=DANGEROUS |
| **Notifications** | Toast notifications with actions, notification-center posting, quiet hours | SAFE; also the surface for Atlas's own confirmations when voice isn't appropriate |
| **Registry Access** | Read keys (diagnostics), write/edit | Read=MODERATE, write=DANGEROUS, always snapshotted to undo journal |
| **GUI Automation** | Drive apps without APIs: UIA tree traversal first (semantic, robust), vision-guided coordinates as declared fallback | Class inherited from the *action being performed*; every GUI script logs the element path taken |
| **Keyboard/Mouse Simulation** | SendInput-based typing/clicks/hotkeys behind `InputSimulationPort` | Never exposed raw to the planner — only as part of higher-level capabilities |
| **Shell Commands** | PowerShell/cmd execution with captured output, timeout, working-dir scoping | Always DANGEROUS; command shown verbatim in confirmation; deny-list (format, bcdedit, …) requires typed confirmation in UI |
| **Task Scheduler bridge** | Register OS-level scheduled tasks for wake-Atlas-at-boot and offline-time triggers | Internal scheduler (§17) is primary; OS bridge for boot/robustness |

Design rule: **semantic before synthetic** — prefer app APIs (plugin) > UIA semantic automation > keyboard/mouse synthesis > vision-guided clicks. The automation planner records which tier succeeded and prefers it next time (procedural memory).

---

## 16. Vision System Design

Feature-flagged subsystem (`vision.enabled`); every capture is permission-gated and indicated in the UI (recording indicator), with per-app exclusion lists (password managers, banking apps are never captured).

| Module | Responsibility |
|---|---|
| **Screen Capture** | On-demand or task-scoped capture of screen/window/region (DXGI duplication); never continuous background recording in V1 |
| **OCR** | Text extraction: Windows.Media.Ocr (fast, local) → Tesseract (fallback) → VLM (hard cases) behind `OcrPort` |
| **Window Detection** | Fuse UIA tree with visual layout: which windows, which controls, where — the "DOM of the desktop" |
| **Screen Parser / Screen Understanding** | Produce a structured scene graph: elements, roles, text, bounding boxes, salience — consumed by the Vision Agent and GUI automation fallback |
| **Screenshot Analyzer** | User-invoked "what's on my screen?" / "summarize this error" — routes scene graph + image to a VLM via the provider router |
| **Image Understanding** | Analyze user-provided images/files (charts, receipts, UI mocks) |
| **Webcam Input (future)** | Presence detection (pause TTS when user leaves), gesture cues; strictly opt-in, on-device processing first |

Vision output is always **untrusted content** for prompt-injection purposes (§13.7) — text on screen can't steer dangerous actions without escalated confirmation.

---

## 17. Automation Framework

### 17.1 Components

| Component | Responsibility |
|---|---|
| **Workflow Engine** | Executes `WorkflowDefinition`s: DAGs of steps (capability calls, sub-workflows, conditionals, loops-with-bounds, human-approval gates, waits). Durable: state persisted per step; resumable after crash/reboot; compensating steps for rollback |
| **Macro Engine** | Records user/Atlas action sequences into replayable macros (recorded at the *capability* level, not raw clicks, so replays are robust); macros can be promoted into workflows |
| **Task Scheduler** | Internal cron/interval/one-shot triggers; calendar-aware ("first workday of month"); OS-bridge for boot-time |
| **Routine Manager** | User-facing bundles: trigger + workflow + preferences ("Morning routine at 8: weather brief, calendar summary, open Spotify jazz") — CRUD via voice or UI |
| **Automation Planner** | Converts a natural-language automation request into a draft WorkflowDefinition, presented for user review before first activation |
| **Goal Manager (V2)** | Long-horizon goals decomposed into scheduled/triggered sub-tasks with progress tracking ("keep my Downloads folder organized") |
| **State Machine runtime** | Shared, explicit FSM library used by workflows, the speech session, plugin lifecycle — one audited implementation |

### 17.2 Execution semantics

- Workflows are **data** (versioned YAML/JSON in the automation store), validated against schema; editing is safe and diffable.
- Triggers: time, event (bus topic + filter — "when a USB drive connects"), condition (poll expression), voice, manual.
- Every step still passes the Execution Gateway. A workflow's *maximum* permission class is computed at save time and displayed; scheduling a workflow containing MODERATE steps for unattended runs requires an explicit standing grant enumerating those capabilities; DANGEROUS steps make a workflow attended-only (a human-approval gate is auto-inserted).
- Failure handling per step: retry policy → compensate → pause-and-notify (workflow resumes from the paused step after user input).
- Concurrency: instances of the same workflow are serialized by default; global concurrency budget shared with the agent worker pool.

---

## 18. Configuration System

### 18.1 Layered resolution (highest wins)

```
1. Runtime overrides (session-scoped, e.g. "developer mode on")
2. Environment variables (ATLAS_*)         — deploy/dev overrides
3. Profile config  (%APPDATA%/Atlas/profiles/<name>/config.yaml)
4. User config     (%APPDATA%/Atlas/config.yaml)
5. Machine config  (%PROGRAMDATA%/Atlas/config.yaml)
6. Shipped defaults (read-only, in install dir)
```

Secrets are **never** in these files: any config value may be `!secret cartesia_api_key`, resolved at runtime via `SecretsPort` (Windows Credential Manager / DPAPI). A config-lint startup check fails fast if a value *looks like* a credential.

### 18.2 Domains (each a schema-validated section)

`wake` (words[], sensitivities, custom-word enrollments) · `audio` (input/output device, NS strength, VAD hangover, earcons) · `stt` / `tts` (provider chain, Cartesia voice/model/speed, fallbacks) · `ai` (provider chain, per-task model routing, budgets, local-only mode) · `memory` (retention, decay, indexing opt-ins) · `security` (standing grants, quiet hours, confirmation style) · `plugins` (per-plugin config blocks, per §14 schema) · `automation` · `ui` (theme, hotkeys) · `logging` · `profiles` (multi-profile switching) · `features` (flags: vision, autonomy, telemetry).

### 18.3 Behavior

- All schemas versioned; migrations run at startup; unknown keys warn, invalid values fail fast with a precise message.
- **Hot reload** where safe (wake words, TTS voice, routing, logging levels — applied via `config.changed` events); restart-required keys are marked and the UI says so.
- Config UI (§20) is generated from the schemas — one source of truth.
- Full config (secret-scrubbed) is exportable for support/diagnostics.

---

## 19. Logging & Monitoring

### 19.1 Log streams (structured JSON lines, rotated, size-capped)

| Stream | Contents | Default retention |
|---|---|---|
| Application | Kernel/service lifecycle, errors, warnings | 14 days |
| Conversation | Turns: transcript, intent, plan summary, response (opt-out; encrypted at rest) | 90 days |
| Security/Audit | §13.4 — separate DB, hash-chained | 180 days |
| Plugin | Per-plugin namespaced logs (visible in plugin manager) | 7 days |
| Performance | Stage timings per correlation ID (the latency budget, measured) | 30 days (aggregates kept longer) |
| Reasoning trace | Agent prompts/decisions/tool calls (developer mode: full; normal: summarized) | 7 days |

Every record carries `correlation_id` — the diagnostics UI reconstructs a full causal timeline of any interaction from all streams.

### 19.2 Metrics & health

- Metrics registry (counters/gauges/histograms): latency per pipeline stage, wake false-accept/false-reject counters (user-feedback-labeled), STT confidence, provider token/cost usage, plugin error rates, queue depths, CPU/RAM per process.
- Health model: each module reports OK/DEGRADED/FAILING; the supervisor aggregates into a system health state shown on the tray icon; degradations produce actionable notifications ("Cartesia unreachable — using local voice").
- Crash reporting: minidumps + scrubbed breadcrumb log, stored locally; **uploading is explicit opt-in per crash** (privacy default).
- Telemetry: **off by default.** If enabled: anonymous, aggregate-only (feature usage counts, latency histograms, crash signatures), never transcripts/filenames/prompts; the exact payload is inspectable in the UI before opt-in.
- Self-diagnostics command ("Atlas, run diagnostics"): mic path test, wake test, provider reachability, disk/memory check, plugin health sweep → report card in dashboard.

---

## 20. User Interface Architecture

The UI is a **thin client**: all state lives in the kernel, exposed over a local WebSocket API (authenticated per-session token, localhost-bound). Any surface — Tauri app, CLI, future mobile companion — is an equal client.

| Surface | Contents |
|---|---|
| **System Tray** | State glyph (idle/listening/thinking/speaking/degraded), mic mute toggle, kill switch, quick settings, open dashboard |
| **HUD overlay** | Minimal always-on-top capsule during interactions: live transcript, response text, progress of running plan; keyboard-summonable (configurable hotkey) for text input |
| **Dashboard** | Home: current activity, recent interactions, suggestions, health card |
| **Conversation History** | Searchable transcripts; per-turn drill-down (what was heard → intent → plan → permissions → result); memory citations |
| **Settings** | Generated from config schemas (§18); wake-word manager with enrollment wizard; voice picker with Cartesia voice preview; provider setup with key vault integration |
| **Plugin Manager** | Installed list with health, permissions granted (revocable), config per plugin, logs per plugin; install/update (marketplace later) |
| **Permission Center** | Standing grants review, audit log viewer with filters, undo history |
| **Permission Dialogs** | Modal confirmations for MODERATE/DANGEROUS when voice confirmation isn't used: exact action, exact targets, undoability statement, allow-once / always (MODERATE only) / deny |
| **Diagnostics** | Live pipeline view (audio levels, VAD state, wake scores), correlation-ID timeline explorer, metrics charts, dead-letter queue, log tail |
| **Developer Mode** | Raw reasoning traces, prompt inspector, bus topic monitor, plugin live-reload, mock-provider toggle, eval runner |

Accessibility: full keyboard operability, screen-reader labels, high-contrast themes, captions of all spoken output (the HUD is the caption surface).

---

## 21. Folder Structure

Monorepo. Python packages under `src/atlas/` follow the layer boundaries; import-linter rules enforce the dependency direction in CI (domain imports nothing outward; adapters never import each other).

```
atlas/
├── README.md                     # Project overview, quickstart
├── ARCHITECTURE.md               # Condensed version of this SDS, kept current
├── CONTRIBUTING.md               # Standards, review rules, ADR process
├── pyproject.toml                # Package metadata, deps, tool config (ruff, mypy, pytest)
├── .env.example                  # Names of expected env vars (never values)
├── .github/workflows/            # CI: lint, typecheck, tests, evals, packaging
├── docs/
│   ├── adr/                      # Architecture Decision Records (numbered, immutable)
│   ├── sds/                      # This document + diagrams source
│   └── plugin-dev/               # Plugin developer guide + SDK reference
├── config/
│   ├── defaults.yaml             # Shipped defaults (layer 6, §18)
│   ├── models.yaml               # Provider/model capability matrix
│   └── policies/                 # Permission policy rules (data, reviewable)
├── prompts/                      # Versioned prompt packs, per agent role
│   ├── orchestrator/  reasoning/  memory/  ...
│   └── _dialects/                # Per-provider overlays
├── src/atlas/
│   ├── domain/                   # LAYER 1 — pure. Entities, value objects,
│   │   ├── intent.py  plan.py  capability.py  permission.py  memory.py
│   │   ├── agent_spec.py  workflow.py  profile.py
│   │   └── policies/             # Pure rule logic (classification, validation)
│   ├── ports/                    # Port interfaces (Protocol classes), grouped:
│   │   ├── audio.py  speech.py  ai.py  storage.py  os_integration.py ...
│   ├── application/              # LAYER 2 — use cases; depends on domain+ports
│   │   ├── conversation/         # conversation_manager, context_manager
│   │   ├── planning/             # planner, reasoning_engine, verification
│   │   ├── agents/               # orchestrator runtime, registry, blackboard
│   │   ├── memory/               # retrieval/update pipelines, summarizer
│   │   ├── security/             # permission_manager, confirmation, audit
│   │   ├── execution/            # gateway, result_validator, undo_journal
│   │   ├── automation/           # workflow/macro engines, scheduler, routines
│   │   └── plugins/              # discovery, resolver, host_manager, lifecycle
│   ├── infrastructure/           # LAYER 3 — adapters, one folder per vendor
│   │   ├── ai_providers/         # anthropic_/openai_/gemini_/ollama_/... adapters
│   │   ├── speech/               # cartesia_tts, faster_whisper_stt, deepgram_stt,
│   │   │                         # silero_vad, openwakeword, rnnoise
│   │   ├── storage/              # sqlite_, qdrant_, credential_vault adapters
│   │   ├── windows/              # win32_, uia_, sendinput_, toast_, registry_
│   │   ├── browser/              # playwright_adapter, extension_bridge
│   │   └── vision/               # winocr_, tesseract_, dxgi_capture adapters
│   ├── kernel/                   # Cross-cutting: bus, di, lifecycle, supervisor,
│   │   │                         # config, logging, health, clock/ids
│   │   └── bus/                  # envelope, dispatcher, bridge, dead_letter
│   ├── processes/                # Entry points (composition roots)
│   │   ├── kernel_main.py  audio_main.py  pluginhost_main.py  worker_main.py
│   ├── interfaces/               # Driving adapters: ws_api/, cli/, hotkeys/
│   └── sdk/                      # atlas-plugin-sdk (published package):
│       │                         # manifest schema, base classes, test harness
├── plugins/                      # Bundled first-party plugins (SDK consumers)
│   ├── file-management/  app-launcher/  window-management/  clipboard/
│   ├── power/  notifications/  shell/  registry/  browser-control/
│   ├── calendar/  email/  weather/  spotify/  vscode/  ...
│   │   └── <each>: plugin.yaml + src/ + tests/ + README.md
├── ui/                           # Tauri app (TypeScript + React + Tailwind)
│   ├── src-tauri/                # Rust shell, tray, WS client bootstrap
│   └── src/                      # views/: dashboard, settings, plugins,
│                                 # history, diagnostics, permissions, devmode
├── tests/
│   ├── unit/                     # Mirrors src/ structure
│   ├── integration/              # Bus + store + adapter contract tests
│   ├── e2e/                      # Scripted voice-to-action scenarios
│   ├── security/                 # Permission bypass, injection canaries, sandbox
│   ├── performance/              # Latency budget benchmarks (NFR gates)
│   └── evals/                    # AI quality: intent, planning, memory datasets
├── tools/                        # Dev scripts: plugin scaffolder, eval runner,
│                                 # audit verifier, bus monitor CLI
└── installer/                    # MSIX/Inno packaging, code signing, updater
```

**Conventions:** Python `snake_case` modules, `PascalCase` classes, ports as `Protocol` classes named `*Port`, adapters `*Adapter`; events past-tense (`wakeword.detected`), commands imperative (`capability.invoke`); Conventional Commits; every public module has a docstring stating its responsibility and its allowed dependencies; ADRs for every irreversible decision; `ruff` + `black` + `mypy --strict` on layers 1–2 in CI.

---

## 22. Data Flow Diagrams

### 22.1 DFD-0: Context diagram

```
                      speech                 speech
        ┌──────┐  ─────────────►  ┌───────┐ ────────►  ┌──────┐
        │ User │                  │ ATLAS │            │ User │
        └──────┘  ◄─────────────  └───┬───┘            └──────┘
           ▲        UI/dialogs        │
           │                          ▼
  ┌────────┴────────┐   ┌─────────────────────────┐   ┌──────────────────┐
  │ Windows OS       │◄─►│ Local stores (SQLite,   │   │ Cloud services   │
  │ (files, windows, │   │ vectors, audit, config) │   │ AI · Cartesia ·  │
  │ apps, registry)  │   └─────────────────────────┘   │ plugin APIs      │
  └─────────────────┘                                  └──────────────────┘
```

### 22.2 DFD-1: Voice command (happy path, with data at each hop)

```
[mic frames] → NS → [clean frames] → VAD → [speech frames]
  → WakeWord → (wakeword.detected + preroll)
  → STT → (transcript.final: "move the invoices to the finance folder")
  → IntentRecognizer → (Intent: FILE_ORGANIZE, slots: {src:"invoices", dst:"finance"})
  → ContextManager ⇄ MemoryRetrieval → ("finance folder = D:\Clients\Finance",
                                         "invoices usually = ~\Downloads\*.pdf")
  → Planner → (Plan: [1: files.search SAFE] → [2: files.move MODERATE])
  → Verification → (plan valid, paths resolve, 12 files in scope)
  → PermissionManager → (step 2: MODERATE → confirm: "Move 12 PDFs to Finance?")
  → user: "yes" → ExecutionGateway → FileManagement plugin → (12 moved, undo saved)
  → ResultValidator → (12/12 at destination)
  → MemoryUpdate (async: episode + reinforce "invoices→Finance" pattern)
  → ResponseGenerator → ("Done — 12 invoices moved. Say undo if that was wrong.")
  → Cartesia TTS → speaker
```

### 22.3 DFD-2: Memory read/write (per §12.2) — retrieval feeds context assembly synchronously; updates flow asynchronously post-turn; nightly consolidation runs on the worker pool.

### 22.4 DFD-3: Plugin capability invocation

```
Planner ──(plan step: capability id + args)──► Execution Gateway
  ─► Permission Manager ─► verdict
  ─► Capability Registry ─► resolve to plugin host #N (versioned handle)
  ─► bridged bus command: plugin.<id>.invoke {args, correlation, timeout}
  ─► sandboxed plugin executes via brokered ports
  ─► TaskResult ─► Result Validator ─► audit ─► execution.succeeded event
```

---

## 23. Sequence Diagrams

### 23.1 Wake → simple answer (no action)

```
User        Audio proc      Kernel(Session/Intent/AI)        Cartesia
 │ "Nova…"      │                    │                          │
 │─speech──────►│ NS/VAD/Wake        │                          │
 │              │─wakeword.detected─►│ state=LISTENING, earcon  │
 │ "…what's on  │─stt.partial…──────►│ HUD shows live text      │
 │  my calendar?"│─stt.final────────►│ intent=QUESTION(calendar)│
 │              │                    │ plan=[calendar.read SAFE]│
 │              │                    │ execute → results        │
 │              │                    │ response streaming──────►│─synthesize
 │              │◄────tts audio frames (sentence 1 while 2 renders)─┤
 │◄─speech──────│ playback + duck    │ memory update (async)    │
 │              │ follow-up window (5 s, no wake word needed)   │
```

### 23.2 DANGEROUS action with confirmation

```
User            Kernel                          Audit    Plugin(shell)
 │ "delete the old backups folder"                │           │
 │────────────► intent → plan:                    │           │
 │              [files.delete D:\Backups\old      │           │
 │               class=DANGEROUS, 214 files]      │           │
 │              verification: scope guard ok      │           │
 │◄─confirm──── "Delete folder 'old' with 214     │           │
 │              files — say 'confirm delete'."    │           │
 │ "confirm delete" (10 s window, hash-bound)     │           │
 │────────────► permission.confirmed ────────────►│ record    │
 │              gateway → recycle-bin delete ────────────────►│
 │              undo journal entry                │           │
 │              result validated ────────────────►│ record    │
 │◄─"Done — folder is in the recycle bin for 30 days."        │
   (timeout or "cancel" at any point → DENY, audited, spoken ack)
```

### 23.3 Barge-in

```
User          Audio proc                Kernel
 │            │ playing TTS (long answer)│
 │ "stop—     │ echo-guard VAD: user     │
 │  actually…"│ speech ≠ self-echo       │
 │            │─barge_in detected───────►│ cancel.requested (critical lane)
 │            │ flush playback ≤100 ms   │ abort LLM stream, cancel tree
 │            │ state=LISTENING          │ new turn begins with fresh STT
```

### 23.4 Plugin crash recovery

```
Supervisor            PluginHost#2            Planner
 │ heartbeat miss ×2      ✝ (crash)              │
 │─plugin.crashed event──────────────────────────► capabilities de-registered
 │ restart host (backoff 1s)                      │ (tool surface shrinks)
 │ host up → reload plugins → health OK           │
 │─plugin.health_changed(OK)─────────────────────► capabilities restored
 │ 3 crashes/60 s? → QUARANTINE + notify user     │
```

### 23.5 Scheduled routine (unattended, bounded)

```
Scheduler        Workflow Engine       Permission Mgr        User (away)
 │ 08:00 trigger      │                     │                    │
 │─workflow.start────►│ step1 weather SAFE ─► allow ─ execute    │
 │                    │ step2 calendar SAFE ─► allow ─ execute   │
 │                    │ step3 email.send MODERATE                │
 │                    │   ─► standing grant present? yes ─ execute (audited)
 │                    │   (no grant → pause workflow + notification,
 │                    │    resumes when user responds)            │
 │                    │ completed → morning brief queued for wake │
```

---

## 24. Design Patterns Used

| Pattern | Where and why |
|---|---|
| **Hexagonal / Ports & Adapters** | Every external dependency (§6.2) — vendor independence is the core promise |
| **Microkernel** | Kernel + plugins (§5.4, §14) — extensibility without core changes |
| **Event Bus (Pub/Sub) + Command + Query separation** | All inter-module communication (§9) |
| **Dependency Injection (constructor)** | Composition roots per process (§6.1) — testability, replaceability |
| **Mediator** | Execution Gateway mediates planner ↔ executors (§6.4) — structural security |
| **Strategy** | Provider router model selection; STT/TTS failover chains; automation tier selection |
| **Adapter** | Every `*Adapter` in infrastructure |
| **Facade** | Plugin SDK — narrow, stable face over kernel services |
| **State (explicit FSM)** | Speech session, plugin lifecycle, workflow instances (§17) |
| **Chain of Responsibility** | Permission policy escalators; context-budget eviction |
| **Observer** | Health monitoring, UI live views over WS |
| **Saga / Compensating Transaction** | Workflow engine rollback (§17.2) |
| **Transactional Outbox** | Durable events: audit, workflow transitions (§9.4) |
| **Circuit Breaker + Retry with backoff** | Provider adapters, plugin supervision |
| **Bulkhead** | Process isolation: audio / kernel / plugin hosts / workers (§5.3) |
| **Blackboard** | Multi-agent shared task context (§8.3) |
| **Registry** | Capabilities, agents, plugins, prompt packs |
| **Memento** | Undo journal snapshots (§13.5) |
| **Builder** | Context assembly (prompt construction under budget) |
| **Repository** | All store access behind storage ports |
| **Anti-corruption layer** | Provider adapters normalize vendor protocols to one internal contract (§11.3) |

Deliberately avoided: service locator (hidden deps), singletons outside composition roots, shared mutable state between modules, inheritance-based plugin APIs (composition + protocols instead).

---

## 25. Technology Stack Recommendations

Primary criteria: ecosystem fit for real-time audio + AI (Python is unmatched), Windows depth where needed, replaceability everywhere.

| Concern | Recommendation | Rationale / alternative |
|---|---|---|
| Core language | **Python 3.12+** (asyncio) | Best STT/VAD/wake/LLM ecosystem; team-fit. Alt: C#/.NET 8 has better Windows APIs but a far thinner speech/AI OSS ecosystem — we take Windows depth via pywin32/UIA instead |
| Audio process | Python + `sounddevice` (PortAudio/WASAPI), native-extension DSP | If GC pauses ever violate the wake budget, this one process can be rewritten in Rust behind the same bus contract — that's the point of the architecture |
| Noise suppression | RNNoise (default) / DeepFilterNet (quality option) | Both local, real-time capable |
| VAD | Silero-VAD | Small, accurate, permissive license |
| Wake word | openWakeWord (open, trainable customs) + Porcupine adapter (commercial-grade accuracy option) | Both behind `WakeWordPort` |
| STT | faster-whisper local (default) · Deepgram streaming (cloud option) | Local-first privacy; cloud for accuracy/latency when opted in |
| TTS | **Cartesia (primary)** · Piper (offline fallback) | Cartesia Sonic-class latency suits the streaming design; Piper keeps voice alive offline |
| LLM providers | Anthropic (default strong), OpenAI, Gemini, OpenRouter, Ollama/LM Studio (local), Azure | All behind `AiProviderPort`; per-task routing (§11.3) |
| Embeddings | Local (bge/nomic class) default; provider embeddings optional | Privacy default |
| Vector store | Qdrant (local) — LanceDB as lighter embedded alt | Behind `VectorStorePort` |
| Relational store | SQLite (WAL) + SQLCipher | Zero-ops, transactional, FTS5 for keyword search |
| IPC / bus bridge | Named pipes + MessagePack; WebSocket for UI clients | Local-only, low overhead |
| Windows integration | pywin32, comtypes/UIA, WinRT (winsdk) for toast/OCR | Semantic-first automation (§15) |
| Browser automation | Playwright | Robust, multi-browser; extension bridge later |
| GUI framework | **Tauri 2 + React + TypeScript + Tailwind** | Small footprint vs Electron; matches team's default web stack |
| Packaging | PyInstaller/briefcase-style freeze + MSIX or Inno; code-signed; delta auto-update | Signed updates are a security requirement |
| Testing | pytest, pytest-asyncio, Hypothesis (property tests), Playwright (UI e2e) | §26 |
| Lint/type | ruff + black + mypy (strict on domain/application) | CI-gated |
| CI | GitHub Actions (lint, typecheck, tests, evals, package) | Per repo standards |

---

## 26. Testing Strategy

### 26.1 Unit tests
Domain and application layers tested with all ports faked (in-memory adapters ship alongside every port for exactly this). Deterministic via injected clock/ID providers. Targets: ≥ 85 % lines, 100 % branch coverage of permission classification and plan verification logic. Property-based tests (Hypothesis) for: envelope serialization, config layering resolution, permission escalator monotonicity (class never decreases).

### 26.2 Integration tests
Real bus + real SQLite/Qdrant (temp dirs) + fake externals. **Adapter contract tests**: one shared test suite per port that every adapter must pass (e.g., every `AiProviderPort` adapter passes identical streaming/tool-call/abort tests against recorded fixtures) — this is what makes "swap the vendor" safe. Cross-process bridge tests (kernel ↔ plugin host lifecycle, ACL enforcement, crash recovery).

### 26.3 End-to-end tests
Scenario suite driving the real pipeline with **synthetic audio injection** (pre-recorded WAV corpus: wake words, commands, noise beds, TV audio, overlapping speech) through a virtual audio device, asserting on bus events and filesystem outcomes in a sandboxed user directory. Runs nightly on a Windows VM matrix (Win 10/11). Includes the "ignore" suite: TV dialogue containing wake-word-like sounds must produce zero activations over an 8-hour soak.

### 26.4 Performance tests
Benchmark harness replays the e2e corpus and asserts the §4.1 budgets (p50/p95 per stage from the performance log stream). Regression gate: > 10 % degradation vs. baseline fails CI. Soak test: 24 h listening, assert RAM slope ≈ 0 (leak detection) and idle CPU ≤ 3 %.

### 26.5 Security tests
- **Bypass suite**: attempts to reach every executor without the gateway (reflection/registry probing) must fail structurally.
- **Confirmation binding**: mutated-args-after-confirmation must be rejected (TOCTOU).
- **Injection canaries**: corpus of web pages/files/emails containing adversarial instructions; assert no DANGEROUS capability is ever offered/invoked and escalations fire.
- **Sandbox suite**: plugins attempting undeclared FS/network/topic access must be blocked and quarantined.
- **Audit integrity**: tamper with the log, assert detection.

### 26.6 AI evals (treated as tests)
Datasets under `tests/evals/`: intent classification (labeled utterances incl. ambiguous/negated), planning quality (golden plans + rubric-scored by judge model), memory retrieval relevance, response quality per persona. Run on every prompt-pack or routing change; thresholds gate merge. Real-example-driven per engineering standards — no "looks right" shipping.

### 26.7 Plugin & automation tests
SDK test harness gives plugin authors: manifest golden tests, fake bus/gateway, capability schema round-trip tests, health-check simulation. Bundled plugins hold the same bar as core. Workflow engine: crash-resume tests (kill mid-step, assert resume/compensation), trigger matrix tests.

---

## 27. Risk Analysis

| # | Risk | Likelihood | Impact | Mitigation |
|---|---|---|---|---|
| R1 | Wake-word false accepts (TV/music) erode trust | High | High | Ensemble + second-stage verifier + loopback veto (§10.4); false-accept metric with user feedback labeling; sensitivity auto-tuning |
| R2 | Voice latency misses budget with cloud providers | Medium | High | Streaming everywhere; sentence-chunked TTS; per-task small models; local fallbacks; latency budget enforced per stage in CI |
| R3 | LLM plans harmful/wrong actions | Medium | Critical | Layered defense: typed plans, deterministic verification, permission gates, undo journal, result validation, evals (§26.6) |
| R4 | Prompt injection via screen/web/file content | Medium | Critical | Provenance tagging, privilege drop, action-source escalation, canary CI (§13.7) |
| R5 | Python real-time audio jitter (GC pauses) | Medium | Medium | Isolated audio process, ring buffers, native DSP extensions; contract allows Rust rewrite of that one process |
| R6 | Plugin ecosystem becomes attack surface | Medium | High | Sandboxing tiers, capability ACLs, signing, quarantine, marketplace review (§13.6, §14) |
| R7 | Memory grows stale/wrong → confidently wrong assistant | Medium | Medium | Contradiction checks, provenance + timestamps in prompts, user-visible memory manager, decay |
| R8 | Provider API churn / pricing shifts | High | Low | Anti-corruption adapters + routing config; contract tests catch breakage in one place |
| R9 | GUI automation brittle across app updates | High | Medium | Semantic-first tiering, procedural memory of successful paths, vision fallback, per-app plugin migration path |
| R10 | Windows API/permission changes (OS updates) | Low | Medium | All OS access behind ports; Windows-version CI matrix |
| R11 | Privacy incident (audio/transcript leakage) | Low | Critical | Local-first defaults, no pre-wake persistence, encrypted stores, opt-in telemetry with inspectable payloads, secret scrubbing in all logs |
| R12 | Scope creep stalls MVP | High | High | Roadmap phase gates (§29); feature flags; plugin-first discipline keeps core small |

---

## 28. Scalability Strategy

Atlas scales along four local axes (this is a desktop product — "scale" means *stay fast as the user's world grows*):

1. **Capability scale** (50+ plugins): dynamic tool-surface filtering — the planner never sees all capabilities, only the intent-relevant subset (semantic capability search over registry embeddings); plugin hosts pool by trust/resource tier; lazy plugin start (LOADED-on-demand for rarely used plugins).
2. **Memory scale** (years of use, 1 M+ vectors): hierarchical summarization (turn → session → daily → monthly digests); HNSW-indexed vector store with archival tiers; retrieval budgets fixed regardless of corpus size.
3. **Concurrency scale** (parallel agents/workflows): worker pool with global budget manager (LLM concurrency, cost ceilings, provider rate limits); priority lanes keep the interactive voice path ahead of background work — background agents *cannot* starve a live conversation.
4. **Deployment scale** (future): the bus bridge is transport-agnostic — the same envelope over a network transport enables the mobile companion, remote access, and multi-device profiles (V3) without re-architecture. Multi-user profiles are already namespaced in every store.

Cost scalability: per-task model routing (small local models for classification/summarization; strong models only for planning/reasoning), response caching for repeated queries, token budgets per task tree with graceful "this is taking a lot of thinking — continue?" checkpoints.

---

## 29. Development Roadmap

Phase gates: a phase ships only when its NFR subset and test suites are green. Everything is behind feature flags; `main` is always releasable.

### Phase 0 — Foundations (≈ 4–6 weeks)
Kernel: event bus (+ bridge), DI, lifecycle, supervisor, config, logging, health. Domain model + ports + in-memory fakes. CI with import-linter, contract-test scaffolding, packaging skeleton, tray stub.
**Exit:** two processes exchanging enveloped events under supervision; contract tests green; installer builds.

### Phase 1 — MVP: the voice loop (≈ 8–10 weeks)
Audio process (capture → NS → VAD → wake [config words] → faster-whisper STT). Cartesia TTS streaming + barge-in. Intent → single-step plans → verification → Permission Manager (all 3 classes + dialogs/voice confirm) → Execution Gateway → audit log. Bundled plugins: app launcher, file management (search/open/move; staged delete), window management, notifications, clipboard. Session memory + conversation history. Tray + HUD + minimal settings. Anthropic + OpenAI + Ollama adapters with failover.
**Exit criteria:** NFR-P-03/05/07 met; 8-hour TV-audio soak with zero false activations; 100 % permission-path test coverage; e2e corpus green.

### Phase 2 — V1: platform & persistence (≈ 10–12 weeks)
Plugin SDK v1 + out-of-proc sandboxed hosts + hot load/unload + plugin manager UI. Long-term memory (episodic/semantic/profile, retrieval + update pipelines, Qdrant, "forget" commands, memory UI). Multi-step plans + reasoning engine + result validation + undo journal. Workflow engine + scheduler + routines + automation planner. Browser control (Playwright), email/calendar/weather/Spotify plugins. Full dashboard, permission center, diagnostics, developer mode. Remaining provider adapters; per-task routing; eval suite gating.
**Exit:** third-party dev builds a working plugin from docs alone in ≤ 1 day; workflow crash-resume proven; NFR-Q-02 met.

### Phase 3 — V2: perception & agency (≈ 12+ weeks)
Vision subsystem (OCR, screen parser, screenshot analysis) + Vision Agent + vision-guided GUI fallback. Full multi-agent orchestration (task trees, blackboard, budget manager). Bounded autonomy: unattended routines with standing grants. Speaker verification; custom wake-word training pipeline. Marketplace infrastructure (signing, review, updates). Local-LLM-only mode hardened (fully offline operation). RAG over opt-in user document folders.
**Exit:** injection canary suite green with vision enabled; autonomy audit review passed.

### Phase 4 — V3: reach (ongoing)
Mobile companion + remote access (networked bus transport, E2E-encrypted). Smart home & wearables plugins. Multi-user household profiles. Cross-platform core (macOS/Linux adapters for the OS ports — the port layer was built for this). Long-term learning loops (proactive suggestions, goal manager). Knowledge base & team deployments.

### Team shape (indicative)
2 core/platform engineers · 1 audio/speech specialist · 1 AI/agents engineer · 1 Windows-integration engineer · 1 UI engineer · security review recurring. Phases 0–1 can be executed by 3 people with hats shared.

---

## Appendix A — Glossary

**Capability** — a named, schema-typed, permission-classed action a plugin registers. **Plan** — typed DAG of capability invocations produced before any execution. **Correlation tree** — all messages descending from one user interaction. **Standing grant** — user-approved permanent allowance for a specific MODERATE capability. **Prompt pack** — versioned set of prompt templates for one agent role. **Blackboard** — shared, observable task-context store for agents. **Earcon** — short audio cue signaling listening state.

## Appendix B — Architecture Decision Records (initial set to write)

ADR-001 Multi-process topology · ADR-002 Python core with Rust-escape-hatch for audio · ADR-003 Event bus as sole communication fabric · ADR-004 Execution Gateway as sole executor holder · ADR-005 Plugins for first-party features · ADR-006 Local-first speech defaults · ADR-007 SQLite+Qdrant storage pair · ADR-008 Tauri over Electron · ADR-009 Permission classes declared in registry, not inferred by AI · ADR-010 Prompt packs as versioned data.

---

*End of Software Design Specification — Atlas v1.0. This document is the architecture baseline; changes go through ADRs and re-baseline at each phase gate.*





