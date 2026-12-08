# ADR-003 · Python-first application and dashboard

Status **Accepted for Revision 5**

Date 2026-12-08

## Context

The application is still an M0 scaffold. The engine, offline protocol probe and benchmark artifacts already use Python. A single application toolchain can cover the planned local dashboard and durable API while preserving the engine's independent execution boundary.

## Decision

- Use FastAPI and Pydantic for the local JSON API. Serve the dashboard on the same origin with Jinja2, HTMX and CSS. Start with standard navigation, bounded polling and ordered evidence cards. Serve version- and digest-pinned static assets locally.
- Use PostgreSQL with SQLAlchemy and Alembic. An independent Python worker claims PostgreSQL jobs, initially with one scan slot. Keep transactional admission, fenced attempts, cleanup ownership, cancellation, bounded retries and atomic publication from [ADR-002](ADR-002-production-architecture.md).
- Keep the worker-to-engine protocol versioned and process-separated. Strip database credentials from the engine environment. Run pinned scanners and repository-reading tools against sealed read-only snapshots in network-disabled isolation. Restrict provider connectivity to a separate client.
- Keep the Python engine, Typer CLI and official SastBench adapter independently runnable with file-based artifacts. Preserve input parity, held-out separation, independent evidence validation, abstention, and precision, recall, MCC, cost and latency reporting.
- Use uv, pytest, Ruff and mypy. Review dependency locks and install verified wheels in an isolated environment. Prefer Python scanner integrations and packaged parser grammars. Flag a tool that needs Node.js, including a bundled copy, and compare alternatives before adoption. Defer Celery and Redis until measured coordination needs justify a broker. Decide on FastMCP packaging at M7.

## Consequences

The application uses Python tooling for development, CI, builds and deployment. Those paths are independent of Node.js, npm, npx, Yarn, pnpm and JavaScript build tooling. The browser runs a pinned, locally served HTMX asset when the dashboard adds fragment interactions. Highly interactive graph views may eventually require more browser code. Jinja2 and HTMX keep early screens URL-addressable and allow independent HTTP workers without a UI session broker. NiceGUI would give richer ready-made components at the cost of a more stateful browser-server connection.

Python packages, scanner binaries, parsers and fixture images remain supply-chain inputs. Changing languages preserves the need for locked dependencies, least privilege and fail-closed isolation. Historical Fedora evidence remains tied to the tested host and runtime.

This decision supersedes the stack selections in [ADR-001](ADR-001-hybrid-architecture.md) and [ADR-002](ADR-002-production-architecture.md). Their local-first rationale, durable execution rules and evaluation boundaries carry forward.
