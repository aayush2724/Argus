# Argus design package — review copy

2026-12-13 · Revision 5 and ADR-004 are accepted. M0 is complete under the amended scope.

## Start here

For the current freeze candidate, begin with [ADR-004](ADR-004-execution-contracts.md), [freeze and blockers](ARCHITECTURE_FREEZE.md), [M0 runtime qualification](M0_RUNTIME_QUALIFICATION.md), and [contract/diagram validation](CONTRACT_VALIDATION.md).

Argus is a local security-review assistant. A deterministic scanner points out suspicious code; a restricted AI investigator examines a frozen copy and provides a verdict with citations. PostgreSQL remembers accepted work and published results. The official SastBench evaluator measures usefulness independently of the dashboard. Reading a report never invokes a model.

For a beginner, read [requirements and use cases](REQUIREMENTS.md), then [system explanation and deployment](SYSTEM_DESIGN.md). For implementation review, continue through [module interfaces and algorithms](LOW_LEVEL_DESIGN.md), [database specification](DATABASE.md), [API/process contracts and examples](API_PROTOCOL.md), [end-to-end diagrams](SYSTEM_FLOWS.md), [security controls](SECURITY_CONTROLS.md), [failure/recovery analysis](FAILURE_ANALYSIS.md), [capacity and operations](CAPACITY_OPERATIONS.md), and [test traceability](TEST_STRATEGY.md). The [consolidated review](PRE_IMPLEMENTATION_REVIEW.md) lists strengths, defects, alternatives and open decisions.

## Status and authority

| Label | Meaning | Evidence / authority |
|---|---|---|
| Implemented | Code or artifacts exist; behavior may still be untested | Current tracked scaffold/helpers, inspected at `0755df5` plus the explicitly recorded uncommitted SFTP fix |
| Verified | A particular test passed on a particular environment | Exact result in [PROGRESS](../PROGRESS.md); historical Fedora tests do not qualify CachyOS or Ubuntu |
| Accepted design | Previously chosen direction; not necessarily implemented | [PLAN Revision 5](../PLAN.md), [ADR-003](ADR-003-python-first-architecture.md), retained durability/isolation intent of ADR-002 |
| Proposed design | Detailed implementation recommendation not accepted as an architecture decision | This package elaborates the accepted [ADR-004](ADR-004-execution-contracts.md); only decisions explicitly accepted there are authoritative, and unresolved specifics remain proposals |
| Assumption | Provisional value or operating condition needing measurement | Explicitly labeled capacity/defaults and local-first trust assumptions |
| Open | A choice or feasibility result not established | Decision register below; no implicit fallback is authorized |

The API health/page, worker check and engine status command exist. No durable worker, scanner, provider adapter, database migration or accuracy study is implemented. Live SFTP staging, base sealing, BusyBox isolation, runtime ownership probes, Q06 product isolation, inert Q07 rehearsal and the inert compatibility smoke passed; the original bundled-analyzer topology remains deferred to M6. Hosted CI passed. November generator feasibility is deferred to M8, and application stale-write integration belongs to M4. M1 Phase 1 (snapshot ingestion, bounded host runtime, pinned offline Semgrep) is implemented and locally qualified. It is stopped at the owner's privileged provisioning and runtime-isolation decisions. See PROGRESS for environment-specific evidence.

## One owner per topic

| Topic | Authoritative source | Other documents do |
|---|---|---|
| Accepted scope and milestone acceptance | PLAN / TODO / ADR-003 | Link, preserve original gates |
| Historical evidence | PROGRESS | Summarize with environment/date limits |
| Requirements and IDs | REQUIREMENTS | Reference `REQ-*` |
| Trust/component/deployment model | SYSTEM_DESIGN; THREAT_MODEL for accepted threat assumptions | Show views of the same boundaries |
| Proposed interfaces and critical algorithms | LOW_LEVEL_DESIGN | Reference method/transaction names |
| Columns, constraints, indexes, lock/transaction catalog | DATABASE | Use names/types; no separate competing schema |
| Wire format, HTTP, hash and compatibility rules | API_PROTOCOL | Examples and flows illustrate these contracts |
| Agent/evidence/research rules | PLAN §2 / EVALUATION, elaborated in review §10–11 | Preserve abstention, parity and score interpretation |
| Resource values and operational policy | CAPACITY_OPERATIONS | Link instead of redefining caps |
| Security enforcement / failure responses | SECURITY_CONTROLS / FAILURE_ANALYSIS | Map to tests; do not imply verification |
| Test IDs, races and requirement mapping | TEST_STRATEGY | Reference `T-*`, `C-*`, `G*` |
| Accepted refinements and deferred decisions | ADR-004 / ARCHITECTURE_FREEZE | Distinguish invariants from unqualified mechanisms |

ARCHITECTURE is a concise overview. Earlier numerical defaults in the review are summarized pointers; CAPACITY_OPERATIONS owns the proposed effective profile. JSON examples under [contracts](contracts/README.md) are review fixtures, not production schemas. A mismatch with an accepted design is a proposed change to discuss, never a silent override.

## Accepted decisions and outstanding qualifications

[ADR-004](ADR-004-execution-contracts.md) records the owner's D01–D10 decisions and the accepted D07 and November-generator amendments. [Architecture freeze candidate](ARCHITECTURE_FREEZE.md) identifies deferred features, resolved contradictions and remaining evidence gates. Revision 5 milestone order remains in force. Owner-approved amendments place official CLI integration in M2/M6, the original bundled-analyzer qualification and smoke in M6, and November generator feasibility in M8 before recent-slice claims. Design details in older review material are historical proposals where they conflict with ADR-004.
