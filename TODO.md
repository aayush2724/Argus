# Argus implementation checklist

All milestones are pending. [Revision 5](PLAN.md#4-milestones-and-acceptance-gates) defines dependencies, costs and demo evidence. Record completed acceptance tests, artifacts and measured costs in [PROGRESS.md](PROGRESS.md).

The [design package](docs/README.md) proposes findings R01–R15, gates G01–G14, requirements REQ-01–REQ-36 and tests T-01–T-36/C01–C18 as supporting analysis. ADR-004 records the owner’s scoped decisions; original M0 acceptance criteria remain required. Design clarification is not acceptance evidence.

## M0 · Feasibility and foundation

**P0 · Start here.**

- [ ] Qualify single-controller fencing and late-start prevention with an inert M0 feasibility probe; the specific mechanism remains open and full durable recovery remains M4. See [freeze candidate](docs/ARCHITECTURE_FREEZE.md).

- [ ] Verify the single offline container isolation gate on the current runtime, then smoke-test the pinned official SastBench evaluator with a bundled agent on about five findings.
- [ ] Generate a one-month recent slice and record prerequisites, provenance and checksums.
- [ ] Verify repository/commit grouping, payload parity, single-commit export and network isolation for analyzer tools.
- [ ] Freeze the seeded repository-level split and keep held-out scoring separate.
- [ ] Validate the independent Python application, worker and engine entry points with reviewed uv locks. Scaffold Compose PostgreSQL, CI, trace propagation and lint/type/test commands.
- [ ] Verify CI and application setup without a JavaScript toolchain. Verify the sources and digests of scanner and parser inputs and any vendored frontend assets.
- [ ] Establish versioned JSON Schema contracts and test Pydantic validation against shared valid and invalid fixtures at the process and artifact boundaries.

## M1 · Deterministic scanner

**P0 · Requires M0.**

- [ ] Build snapshot ingestion, pinned offline Semgrep execution and normalized finding IDs.
- [ ] Add scan CLI, basic reports, SARIF round-trip and recorded product filters.
- [ ] Test redaction and report scanner scope and omissions.
- [ ] Verify expected findings, resource bounds and isolation on inert fixtures.

## M2 · Single-shot AI triage

**P0 · Requires M1.**

- [ ] Add provider interface and Gemini, Groq and Ollama adapters with capability checks.
- [ ] Implement single-shot verdicts, evidence validation and usage/cost accounting.
- [ ] Run the Python adapter through the official evaluator with API, UI and PostgreSQL absent.
- [ ] Run the matched dev gate and record schema, budget and evidence failures.

## M3 · Agentic code investigation

**P0 restricted tooling and P1 expanded fixtures · Requires M2.**

- [ ] Implement jailed file tools and JS/TS/Python symbol lookup with Tree-sitter.
- [ ] Add the multi-step loop, checkpoints and turn, token, time and tool limits.
- [ ] Test traversal, symlinks, resource bounds and prompt-injection behavior.
- [ ] Assess the paired dev ablation and record any research scope revision.

## M4 · Durable backend

**P0 · Requires M3.**

- [ ] Define SQLAlchemy tables and Alembic migrations and test against local PostgreSQL.
- [ ] Implement repository, scan, findings and evaluation endpoints with FastAPI and Pydantic validation.
- [ ] Implement scan/job/attempt transactions, bounded claims, leases, heartbeats, polling and backoff.
- [ ] Test shutdown, timeout, cleanup, cancellation and resume after killing a worker during an authorized call. Assert unknown cost is reserved and late writes fail.
- [ ] Test HTTP 202, duplicate job admission, concurrent claims, guarded partial writes, transactional rollback, conflicting report replay and schema mismatch.

## M5 · Product interface

**P1 · Requires M4.**

- [ ] Build same-origin Jinja2 and HTMX repository management, scan launch/cancel and persisted progress polling. Verify escaping and CSRF protection for UI forms.
- [ ] Add findings, redacted investigation details, usage/cost, a cited visual chain and history.
- [ ] Add the artifact-only Evaluation Lab and flag incompatible comparisons.
- [ ] Smoke-test terminal states, client errors, pagination and rendering of untrusted text.

## M6 · Evaluation and reliability

**P0 evaluation and P1 recovery demo · Requires M0 split, M3 engine and M4 for the recovery demo.**

- [ ] Freeze model/configuration manifests and scoring rules before held-out scoring.
- [ ] Run official matched single-shot, tool-loop and free-model configurations within explicit caps.
- [ ] Verify leakage checks, scoring, score coverage, costs and artifact-based reproduction.
- [ ] Sample evidence relevance separately from verdict correctness and citation validity.
- [ ] Demonstrate restart without duplicate final results and publish benchmark outcomes with run IDs.

## M7 · Developer integrations

**P0 core regression and P1 integrations · Requires M3 and M6 scoring tooling.**

- [ ] After the CLI works end to end, select and pin the FastMCP packaging, then expose `audit_repo` and `triage_finding` over stdio.
- [ ] Smoke-test both tools from a supported client with fixture responses and the application and PostgreSQL stopped. Verify schema-valid responses and rejection of disallowed paths and malformed findings.
- [ ] Document local client setup and save the smoke-test transcript for the M7 demo.
- [ ] Verify Markdown, JSON and SARIF output and isolate diagnostics from stdio protocol messages.
- [ ] Wire the fixed 20-finding dev replay regression and document the capped live smoke.

## M8 · Research and final presentation

**P1 · Requires M6/M7.**

- [ ] Expand the held-out evaluation with repeats, confidence intervals and matched baselines.
- [ ] Run the post-cutoff slice when model cutoff provenance supports it.
- [ ] Publish reproducible language/CWE breakdowns, failure analysis and technical write-up.
- [ ] Include architecture diagrams, a clean-start demo and measured resume claims with run or test references.

## P2 · Deferred

- [ ] Revisit Celery and Redis or streaming progress only when measurements justify them.
- [ ] Revisit hosted operation, authentication, GitHub Actions product integration and expanded scanners separately.
- [ ] Treat automatic fixes as a separate design change. Preserve separate untriaged sections if OSV-Scanner or Gitleaks are added.

