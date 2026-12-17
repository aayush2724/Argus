# Argus implementation checklist

M0 is complete. M1 is IN PROGRESS: Phase 1 implementation is locally qualified and stopped at the privileged provisioning approval boundary; Phase 2 has not started. [Revision 5](PLAN.md#4-milestones-and-acceptance-gates) defines dependencies, costs and demo evidence. Record completed acceptance tests, artifacts and measured costs in [PROGRESS.md](PROGRESS.md).

The [design package](docs/README.md) proposes findings R01–R15, gates G01–G14, requirements REQ-01–REQ-36 and tests T-01–T-36/C01–C18 as supporting analysis. The [D07 amendment](docs/ADR-004-execution-contracts.md#owner-approved-amendment-to-d07--2026-12-13) moves the bundled-analyzer smoke and its actual topology qualification to M6. The [closure decisions](docs/ADR-004-execution-contracts.md#owner-approved-m0-closure-decisions--2026-12-13) align G03 with the amended roadmap and move November feasibility to M8.

## M0 · Feasibility and foundation

**P0 · Complete under the amended scope.**

- [x] Qualify single-controller fencing, late-start prevention, crash/reboot recovery and takeover with inert M0 probes; the specific mechanism remains open and full durable recovery remains M4. See [runtime qualification](docs/M0_RUNTIME_QUALIFICATION.md).

- [x] Verify the single offline container isolation gate on the current runtime. See the [BusyBox gate evidence](benchmarks/vm/BUSYBOX_GATE.md).
- [x] Qualify product isolation and pass the inert evaluator rehearsal.
- [x] Verify pinned-task protocol and failure behavior with the inert analyzer.
- [x] Verify dataset grouping, payload parity, single-commit export and the approved inert product/evaluator isolation rehearsals. Original bundled-analyzer topology qualification remains deferred to M6 by the owner-approved D07 amendment.
- [x] Freeze the seeded repository-level split and keep the manifest in the private scorer evidence directory.
- [x] Validate Python application, worker and engine entry points with reviewed uv locks; run the bounded PostgreSQL Compose health/SQL check and add local lint/type/test/CI entry points.
- [x] Qualify pinned Tree-sitter Python/JavaScript/TypeScript parsers and the Semgrep local canary on CPython 3.13.18; establish trace-context feasibility through the versioned engine-request contract round trip. These are inert compatibility checks, not M1 scanning or API/worker runtime propagation.
- [x] Pass [hosted CI run 49089355915](https://github.com/aayush2724/Argus/actions/runs/49089355915) on the reviewed checkpoint.
- [x] Render and validate all 27 Mermaid diagrams with the reviewed Node-free tools. No frontend script is currently vendored. Record artifact provenance if one is introduced in M5.
- [x] Establish versioned API/IPC/checkpoint/report/usage/evaluation schemas, strict Pydantic models and shared positive/negative fixtures with Draft 2020-12 parity. Live boundary integration remains in the milestone that implements each boundary.

## M1 · Deterministic scanner

**P0 · M0 prerequisite met. IN PROGRESS: Phase 1 implementation locally qualified; awaiting owner provisioning approval, then qualification as `argus-runner` and the Phase 1 learning checkpoint. G07 not passed.**

First implementation plan and acceptance checks: [M1 deterministic scanner](docs/M1_IMPLEMENTATION_PLAN.md).

- [x] Phase 1 slice 1: immutable Git snapshot ingestion with deterministic manifests, adversarial fixtures and retry verification.
- [x] Phase 1: owner identity decisions (content vs manifest vs execution digests), object-store and Git-version hardening, trusted-digest retry, scoped staging cleanup.
- [x] Phase 1: bounded host runtime (systemd user unit + bubblewrap), isolated ingestion and read-only snapshot mounts. Locally qualified; hosted CI skips live containment tests.
- [x] Phase 1 security fixes:
  - worker writes only its own staging, with copy-while-hashing publication (superseded 2026-12-17 by the object relay)
  - positively identified gated start with fail-closed cleanup
  - execution limits bound to a trusted configuration digest
  - snapshot re-verified before launch, through the sandbox's mount view and after the scan
  - seccomp deny-list and `--disable-userns`
  - peak-memory reporting
- [x] Phase 1: pinned offline Semgrep (native engine, hashed rules) with positive/negative fixtures, coverage, timeout, cancellation, OOM, output-limit and exact cleanup checks. Locally qualified.
- [x] Phase 1 final hardening (2026-12-17):
  - snapshot completeness proven by the parent from the approved commit's hash chain (object relay); the worker has no writable host path
  - manifest format unchanged (v2)
  - exact relay spool cap, tree-bytes bound on every path and disk admission check
  - live qualification fail-closed with `ARGUS_REQUIRE_LIVE=1`
- [x] OWNER decisions 2026-12-17: option C approved; untrusted repositories require VM-backed execution; host runtime restricted to trusted development fixtures; no equivalence with M0 claimed.
- [x] Reviewed, checksum-pinned deployment (`engine/deploy/build-artifacts.sh`), venv recreated from the lock, exact-resource rollback; rehearsed unprivileged (165 passed from the deployed copy).
- [x] Enforce the trusted-fixture restriction in code: root-owned allowlist of fixture commits and content digests (`argus/runtime/data/host-fixtures.json`), refused with `untrusted_requires_vm`; no caller flag.
- [x] Implement option C in `run_bounded` (helper-staged user + mount namespace, `nsenter --setuid`, per-process host UID/GID check, fdinfo gate identification); identity mode recorded in the execution identity (`argus.execution-config.v2`).
- [x] Offline, hash-checked wheel bundle built unprivileged; checksum-pinned bundle with a single `SHA256SUMS` pin; fail-closed `provision.sh` with ledger-based rollback; full unprivileged rehearsal.
- [x] OWNER: provisioned, deployed, verified and qualified as `argus-runner` (184 live passed, 0 skipped; `oom` 2 passed). Account stays provisioned for Phase 2.
- [ ] Phase 1 checkpoint commit (awaiting owner approval).
- [ ] VM-backed path before any non-fixture source; source onboarding into the account (not designed).
- [ ] Before any non-fixture source: VM-backed execution reusing the sealed base, a fresh overlay, pinned staging, the Q06 profile and the same pinned artifacts; check guest Git >= 2.44.
- [ ] Phase 1 learning checkpoint and owner approval before Phase 2.
- [ ] Design source onboarding for the dedicated account, which cannot read the operator's home.
- [ ] Open Phase 1 limitations to review at the checkpoint:
  - the seccomp policy is a deny-list, not an allow-list
  - host glibc and `uname` are recorded but not pinned
  - disk admission is advisory (races, no reservation across concurrent ingestions); store size and retention have no quota
  - `seal_snapshot` (in-process) must stay unwired from untrusted sources
- [ ] Phase 2: normalized finding IDs and deduplication.
- [ ] Add scan CLI, basic reports, SARIF round-trip and recorded product filters.
- [ ] Test redaction and report scanner scope and omissions.
- [ ] Verify expected findings, resource bounds and isolation on inert fixtures.

## M2 · Single-shot AI triage

**P0 · Requires M1.**

- [ ] Add provider interface and Gemini, Groq and Ollama adapters with capability checks.
- [ ] Implement single-shot verdicts, evidence validation and usage/cost accounting.
- [ ] Verify official CLI integration with the Python adapter with API, UI and PostgreSQL absent.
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
- [ ] Test shutdown, timeout, cleanup, cancellation and resume after killing a worker during an authorized call. At the real transaction boundary, assert unknown cost stays reserved and stale progress, authorization and final publication writes all fail.
- [ ] Test HTTP 202, duplicate job admission, concurrent claims, guarded partial writes, transactional rollback, conflicting report replay and schema mismatch.

## M5 · Product interface

**P1 · Requires M4.**

- [ ] Build same-origin Jinja2 and HTMX repository management, scan launch/cancel and persisted progress polling. Verify escaping and CSRF protection for UI forms.
- [ ] Add findings, redacted investigation details, usage/cost, a cited visual chain and history.
- [ ] Add the artifact-only Evaluation Lab and flag incompatible comparisons.
- [ ] Smoke-test terminal states, client errors, pagination and rendering of untrusted text.

## M6 · Evaluation and reliability

**P0 evaluation and P1 recovery demo · Requires M0 split, M3 engine and M4 for the recovery demo.**

- [ ] Resolve the quarantined bundled-analyzer dependencies, qualify its actual pinned topology, then run its five-finding official smoke before measurement.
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
- [ ] Complete the November 2026 one-month feasibility reproduction before any recent-slice research claims, with the reviewed dependency profile, pinned and hashed local rules, provenance and qualified isolated runtime required by ADR-004. Exclude its non-equivalent output from official scoring and the frozen held-out split. Published-methodology equivalence remains unresolved.
- [ ] Run the post-cutoff slice when model cutoff provenance supports it, subject to the November feasibility gate above.
- [ ] Publish reproducible language/CWE breakdowns, failure analysis and technical write-up.
- [ ] Include architecture diagrams, a clean-start demo and measured resume claims with run or test references.

## P2 · Deferred

- [ ] Revisit Celery and Redis or streaming progress only when measurements justify them.
- [ ] Revisit hosted operation, authentication, GitHub Actions product integration and expanded scanners separately.
- [ ] Treat automatic fixes as a separate design change. Preserve separate untriaged sections if OSV-Scanner or Gitleaks are added.

