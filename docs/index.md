# Atlas Developer Documentation

Atlas is a production-grade AI Operating System Companion for Windows. This site documents how
to set up, develop, and extend the project.

**Current phase: Foundation.** The repository contains core infrastructure only — configuration,
logging, dependency injection, event bus, plugin framework skeleton, SQLite bootstrap, and the
application lifecycle. Voice, AI, memory, automation, and Windows control arrive in later phases.

## Governing documents

| Document | Purpose |
|---|---|
| [`PROJECT-CHARTER.md`](../PROJECT-CHARTER.md) | Authoritative technology decisions, engineering principles, roadmap |
| [`ATLAS-SDS.md`](../ATLAS-SDS.md) | Full architecture specification (subsystems, pipelines, security model) |

## Where to go

- [Setup](setup.md) — get from a clean machine to a running Atlas
- [Development Guide](development.md) — workflow, quality gates, conventions
- [Project Structure](project-structure.md) — what every folder is for
