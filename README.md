# Atlas

**Atlas** is a production-grade AI Operating System Companion for Windows — a wake-word voice
assistant that reasons, plans, remembers, and safely operates the machine on the user's behalf.

> **Status: Phase 1 — Foundation.** This repository currently contains the core infrastructure
> only (configuration, logging, dependency injection, event bus, plugin framework skeleton,
> application lifecycle). No voice, AI, memory, automation, or Windows-control features are
> implemented yet. Running Atlas starts the core runtime and waits.

Governing documents:

- [`PROJECT-CHARTER.md`](PROJECT-CHARTER.md) — authoritative technology decisions & engineering principles
- [`ATLAS-SDS.md`](ATLAS-SDS.md) — full architecture specification
- [`docs/`](docs/) — setup, development guide, project structure

## Requirements

- Windows 11 (primary target; the foundation itself is cross-platform)
- Python **3.12+**
- [uv](https://docs.astral.sh/uv/) (package & environment manager)
- Git

## Quickstart

```powershell
# 1. Clone and enter the repository
git clone <repo-url> Atlas
cd Atlas

# 2. Create the virtual environment and install all dependencies (incl. dev tools)
uv sync

# 3. Create your local environment file (never committed)
copy .env.example .env

# 4. Run Atlas
uv run atlas
```

You should see the startup banner and the message that Atlas core infrastructure is initialized.
Press `Ctrl+C` to shut down gracefully.

## Development

```powershell
uv run ruff format .        # format
uv run ruff check .         # lint
uv run mypy                 # type-check (strict)
uv run pytest               # tests with coverage gate (>= 90 %)
uv run pre-commit install   # one-time: enable commit hooks
```

Or run everything at once: `powershell -File scripts/check.ps1`

See [`docs/development.md`](docs/development.md) for the full guide and
[`docs/project-structure.md`](docs/project-structure.md) for what lives where.

## Configuration

Layered configuration, highest layer wins (no secrets in any YAML file):

1. `config/default.yaml` — shipped defaults
2. `config/<environment>.yaml` — per-environment overrides (`ATLAS_ENV`, default `development`)
3. Environment variables — `ATLAS__SECTION__KEY=value` (e.g. `ATLAS__LOGGING__LEVEL=DEBUG`)

Secrets (API keys) go in `.env` / the OS environment only.

## License

License not yet finalized — see [`LICENSE`](LICENSE). All rights reserved until then.
