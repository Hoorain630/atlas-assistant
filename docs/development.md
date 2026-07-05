# Development Guide

## Quality gates (all enforced in CI)

| Gate | Command | Standard |
|---|---|---|
| Formatting | `uv run ruff format --check .` | Ruff formatter, 100-col lines |
| Linting | `uv run ruff check .` | Zero warnings; docstrings required on public APIs |
| Types | `uv run mypy` | Strict mode; all code annotated |
| Tests | `uv run pytest` | Coverage ≥ 90 % (build fails below) |

Run everything: `powershell -File scripts/check.ps1`

## Workflow

1. Branch from `main`: `feature/<topic>` or `fix/<topic>`.
2. Develop with tests. New code lands with its tests in the same PR.
3. Conventional Commits: `feat:`, `fix:`, `chore:`, `docs:`, `refactor:`, `test:`.
4. PR → CI green → review → merge. No direct commits to `main`.
5. Architecture-affecting changes need an ADR referencing the charter.

## Engineering rules that reviewers enforce

These come from `PROJECT-CHARTER.md` §8 and are non-negotiable:

- **No secrets in code or YAML** — environment/.env only.
- **Vendor SDK imports live only inside that vendor's adapter** — everything external is
  reached through an interface in `src/atlas/interfaces/`.
- **Modules communicate via the event bus or injected interfaces** — never by importing
  another module's internals.
- **Every service supports DI** — dependencies via constructor; no globals, no service
  locators outside `AtlasApplication._register_services` (the composition root).
- **Async discipline** — no blocking calls on the event loop (`ASYNC` lint rules watch this).
- **Docstrings on all public interfaces** (`D` lint rules), typed everything (mypy strict).
- **Composition over inheritance**; no cross-module base classes.

## Testing conventions

- Tests mirror the source layout under `tests/unit/`.
- `pytest-asyncio` is in auto mode — `async def` tests just work.
- Use `tmp_path` for anything touching the filesystem; tests must not write to the repo.
- Every bug fix adds the test that would have caught it.

## Adding a future subsystem (Phase 2+ pattern)

1. Define the interface in `src/atlas/interfaces/`.
2. Implement the adapter in its subsystem package (e.g. `src/atlas/ai/openai_provider.py`).
3. Register it in the composition root behind the interface.
4. Ship the in-memory fake alongside for tests.
5. Communicate with the rest of Atlas only via the event bus and injected interfaces.

## Logging

```python
from atlas.core.logging import get_logger, get_stream_logger, LogStream

logger = get_logger("mymodule")            # -> logs/atlas.log + console
security = get_stream_logger(LogStream.SECURITY)  # -> logs/security.log too
```

Never call `logging.basicConfig` or attach handlers yourself.

## Docs

`uv run mkdocs serve` previews this documentation site locally (add mkdocs to dev deps when
docs work begins in earnest; docs are plain Markdown and readable without it).
