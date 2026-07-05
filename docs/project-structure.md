# Project Structure

```
Atlas/
├── PROJECT-CHARTER.md      # Authoritative tech decisions & principles
├── ATLAS-SDS.md            # Full architecture specification
├── pyproject.toml          # Package metadata, deps, ruff/mypy/pytest config
├── uv.lock                 # Locked dependency versions (committed)
├── config/                 # Layered YAML configuration (no secrets, ever)
│   ├── default.yaml        #   shipped defaults
│   ├── development.yaml    #   ATLAS_ENV=development overrides
│   └── production.yaml     #   ATLAS_ENV=production overrides
├── src/atlas/              # The application package (src layout)
│   ├── __main__.py         #   entry point: python -m atlas / `atlas`
│   ├── core/               #   kernel: lifecycle, DI container, errors,
│   │                       #   logging, health, banner
│   ├── config/             #   settings models + layered loader
│   ├── events/             #   event bus + envelope (sole comms fabric)
│   ├── interfaces/         #   public Protocols; all external deps go
│   │                       #   through interfaces defined here
│   ├── models/             #   shared domain models (health, ...)
│   ├── plugins/            #   plugin framework: manifest, manager
│   ├── database/           #   SQLite engine + schema-version bootstrap
│   ├── services/           #   feature services (Phase 2+)
│   ├── utils/              #   small dependency-free helpers
│   ├── execution/          #   AIS/Action DSL + gateway/permission/verifier/
│   │                       #   registry/policy/audit CONTRACTS
│   ├── runtime/            #   IMPLEMENTED execution core: runtime manager,
│   │                       #   gateway, capability registry, permission/
│   │                       #   policy/confirmation engines, hash-chained
│   │                       #   audit (data/audit.db), background tasks
│   │                       #   — see docs/architecture/runtime-core.md
│   ├── providers/          #   External integrations behind protocols:
│   │                       #   ai (OpenAI), stt+tts (Cartesia), browser
│   │                       #   (Playwright), ocr (EasyOCR), vision (OpenCV),
│   │                       #   storage (ChromaDB)
│   ├── agents/             #   AgentSpec/Task/Result contracts + role
│   │                       #   packages (planner, reasoning, research, ...)
│   ├── prompts/            #   Markdown prompt packs (data — never in .py)
│   ├── workflows/          #   Declarative YAML workflow definitions (spec)
│   ├── security/           #   [future] permission mgr, audit, encryption,
│   │                       #   sandbox, policy services
│   ├── telemetry/          #   [future] metrics, startup timing, CPU/RAM
│   ├── api/                #   [future] local REST / WebSocket / IPC
│   ├── ai/                 #   [Phase 2+] intent, planner, reasoning features
│   ├── voice/              #   [Phase 2+] audio pipeline (consumes providers/)
│   ├── memory/             #   [Phase 2+] memory pipelines (consumes storage)
│   ├── automation/         #   [Phase 2+] workflow engine, scheduler
│   ├── system/             #   [Phase 2+] Windows integration
│   ├── vision/             #   [Phase 3+] screen analysis features
│   ├── web/                #   [Phase 2+] browser features
│   └── ui/                 #   [Phase 2+] tray, dashboard client
├── plugins/                # Installed/first-party plugin directories
│                           # (each contains plugin.yaml + code)
├── tests/
│   └── unit/               # Mirrors src/; integration & e2e come later
├── docs/                   # This documentation (MkDocs site)
├── scripts/                # Developer scripts (check.ps1, ...)
├── assets/                 # Icons, sounds (future)
├── logs/                   # Runtime logs (git-ignored contents)
├── data/                   # SQLite/Chroma data (git-ignored contents)
├── .github/workflows/      # CI pipeline
├── .vscode/                # Shared editor settings & extensions
├── .env.example            # Documented env var names (values never committed)
└── .pre-commit-config.yaml # Fast local hooks
```

## Rules that keep this structure honest

- **`src/atlas/interfaces/` is the boundary**: business code depends on these Protocols,
  never on vendor SDKs. Vendor imports live only in the adapter that wraps them.
- **`core/` has no product features** — it is deliberately small and stable.
- **Placeholder packages** (`ai/`, `voice/`, …) contain only a docstring stating their
  future responsibility; they exist so imports, docs, and CI wiring don't churn later.
- **`plugins/` (repo root)** holds plugin *installations* (manifest + code per directory);
  `src/atlas/plugins/` holds the *framework* that manages them.
- **Nothing outside `logs/` and `data/` is written at runtime.**

## Naming conventions

- Modules/functions: `snake_case`; classes: `PascalCase`; constants: `UPPER_SNAKE`.
- Interfaces are Protocols named for the contract (`Service`), adapters for vendor + role
  (`OpenAIProvider`, `CartesiaSpeech`) — coming in Phase 2.
- Event topics: `namespace.past_tense` (`plugin.loaded`, `system.startup`).
- One responsibility per module, stated in its docstring.
