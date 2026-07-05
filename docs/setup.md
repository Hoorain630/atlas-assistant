# Setup

## Prerequisites

| Tool | Version | Install |
|---|---|---|
| Windows | 11 (10 works for the foundation) | — |
| Python | 3.12+ | `winget install Python.Python.3.12` or python.org |
| uv | latest | `powershell -c "irm https://astral.sh/uv/install.ps1 | iex"` |
| Git | latest | `winget install Git.Git` |
| VS Code | latest (recommended) | `winget install Microsoft.VisualStudioCode` |

## Install

```powershell
git clone <repo-url> Atlas
cd Atlas

# Creates .venv and installs runtime + dev dependencies from the lockfile
uv sync

# Local environment file (git-ignored; see the comments inside)
copy .env.example .env

# Optional: enable pre-commit hooks
uv run pre-commit install
```

`uv sync` creates the virtual environment automatically (`.venv/`) — you never need to
activate it manually; prefix commands with `uv run` instead.

### Optional feature dependencies (later phases)

Heavy dependencies are declared but not installed by default:

```powershell
uv sync --extra vector     # ChromaDB
uv sync --extra web        # Playwright
uv sync --extra desktop    # PyAutoGUI
uv sync --extra vision     # EasyOCR + OpenCV
uv sync --extra packaging  # PyInstaller
```

## Run Atlas

```powershell
uv run atlas          # console script
# or
uv run python -m atlas
```

Expected output: the startup banner, plugin/health summary, and
`Core infrastructure initialized — ready for future modules.`
Press `Ctrl+C` for a graceful shutdown.

## Configuration

1. `config/default.yaml` — shipped defaults (committed)
2. `config/development.yaml` / `config/production.yaml` — selected by `ATLAS_ENV`
3. Environment variables — `ATLAS__SECTION__KEY=value` overrides anything

Secrets go **only** in `.env` or the OS environment. Any secret-looking value in YAML is a bug.

## Verify your installation

```powershell
powershell -File scripts/check.ps1
```

This runs format check, lint, strict type-checking, and the test suite with the coverage gate.
All four must pass before you commit.
