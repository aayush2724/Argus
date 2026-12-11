# Architecture freeze candidate — qualification pending

Owner decisions D01–D10 are accepted as recorded in [ADR-004](ADR-004-execution-contracts.md); Revision 5 milestone dependencies and all original M0 gates remain in force. Documentation freeze candidate, with independent JSON Schema and Mermaid rendering validation pending. This is not a declaration of runtime or M1 readiness.

## Accepted scope

- M1 accepts immutable committed revisions only; request and execution identities are distinct. Full HTTP idempotency belongs to M4.
- One controller and runtime fencing must prevent late starts and stale writes; the concrete mechanism requires M0 feasibility and full recovery belongs to M4.
- Reserve, authorize and settle each model transmission separately; retain unknown usage conservatively. Sophisticated late accounting corrections are deferred.
- Use protected private per-scan snapshots and controlled manual retention. Working-tree scans, automatic snapshot registry, tombstones and garbage collection are deferred.
- M0 owns exact canonical serialization, versioned contracts, shared fixtures, reviewed locks and relevant artifact pins. Product and evaluator isolation require separate qualification.
- Limits are provisional; measure the owner's reported 16 GB RAM, eight logical CPUs and GTX 1650 configuration. Eight GB remains a separate intended minimum target, not a tested guarantee. No mandatory paid spend.
- A policy-downgraded verdict must not inherit or invent confidence. Official evaluator compatibility remains unverified.

## Contradictions found and disposition

| Earlier draft | Accepted decision | Disposition |
|---|---|---|
| Working-tree export before admission | D02 defers it | No working-tree mode in M1; no early snapshot-admission machinery. |
| Registry, tombstones and automatic GC in DB and diagrams | D05 manual retention | Deferred; removed from active physical schema and lifecycle diagrams. |
| Append-only late correction table and replay | D04 defers sophisticated corrections | Keep unknown bounds conservative; removed from active schema and flows. |
| Durable start-gate record treated as mandatory mechanism | D03 accepts invariants only | Gate is one unqualified candidate, not an accepted implementation; late-start and cleanup races must pass. |
| D01 branch resolution and full HTTP behavior in M1 | M1 immutable committed revisions; M4 HTTP | Source identity exists in M1; request replay service is M4. |
| 8 GB described as current host | 16 GB/8 logical CPUs/GTX 1650 reported by owner | 8 GB is an unverified intended minimum, not this host's RAM. GPU support and available VRAM unmeasured. |
| Prior review marked proposals unaccepted | Owner accepted scoped decisions | ADR-004 records acceptance, while other low-level specifics remain proposals. |

## Qualification checklist

- [x] Reconcile active database schema, flows and test specifications with the owner-approved scope (documentation review only).
- [ ] Validate all illustrative JSON Schemas and fixtures using an independently reviewed Draft 2020-12 validator, including format checks and negative cases; prove Pydantic/schema parity at M0.
- [ ] Validate/render every Mermaid diagram with an approved Node.js-free toolchain; no such validator was available in this execution environment.
- [ ] Repair guest SFTP and prove bounded staging/teardown; seal base and validate overlay.
- [ ] Prove no-network isolation and cleanup for the product and evaluator tool topologies, and demonstrate single-controller/late-start invariants with an inert M0 probe. Exact mechanism remains open.
- [ ] Complete the original official evaluator bundled-agent smoke, protocol/score/error and label/history parity checks, generator one-month slice and repository-family split.
- [ ] Review both uv locks, required M0 artifact sources/digests, DB readiness, CI and shared contract fixtures. Provider-specific qualification belongs to M2; MCP packaging to M7.
- [ ] Measure host/guest peak memory, CPU, process counts, disk, scanner duration and GPU/model suitability; retain 8 GB as an independent unverified target.
- [ ] Verify evaluator handling of abstention with missing final confidence without inventing scores.

Critical uncertainty: no demonstrated runtime mechanism currently guarantees that a delayed old process cannot start or survive cleanup while preserving the product and evaluator boundaries. Until the M0 evidence exists, the architecture is not ready to begin M1.

## Validation outcome

The 36 traceability mappings were reviewed for semantic ownership, failure coverage and milestone fit; gaps were strengthened in [TEST_STRATEGY](TEST_STRATEGY.md#semantic-traceability-review--2026-12-12). Limited static checks covered 27 Mermaid blocks, sequence participants, physical ER entity references and deferred-mechanism tokens. All 14 illustrative JSON files parse; commit/decimal regexes passed narrow spot checks. These are not Mermaid rendering or JSON Schema validation. See [validation procedure](CONTRACT_VALIDATION.md) for the exact missing tools and required procedure, and [M0 runtime qualification](M0_RUNTIME_QUALIFICATION.md) for executable evidence objectives.
