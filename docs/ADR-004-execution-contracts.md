# ADR-004 · Accepted architecture refinements

Status **Accepted by owner, 2026-12-11; feasibility and implementation remain pending.** This refines Revision 5 without changing its milestone dependencies. [Freeze candidate](ARCHITECTURE_FREEZE.md).

| ID | Decision | Timing / limitation |
|---|---|---|
| D01 | Separate submitted-request identity and resolved execution identity. | M1 accepts immutable committed revisions; full HTTP idempotency is M4. |
| D02 | Defer working-tree scanning. | No pre-admission working-tree capture in M1. |
| D03 | Single controller, runtime fencing and late-start prevention are mandatory invariants. | Mechanism remains open pending M0 feasibility; full durable recovery is M4. |
| D04 | Separate reservation, dispatch authorization and settlement; retain uncertain usage conservatively. | M2 accounting; M4 durable coordination; sophisticated late corrections deferred. |
| D05 | Private per-scan snapshots and controlled manual retention; protect active inputs. | Registry, tombstones and automatic GC deferred. |
| D06 | Precise canonical serialization, versioned contracts and shared validation fixtures. | M0; actual fixtures and parity tests remain pending. |
| D07 | Qualify runtime isolation independently for product and evaluator topologies. | M0 product and inert evaluator evidence. The original bundled-analyzer topology is scheduled in M6 by the amendment below and remains a pre-execution security gate. |
| D08 | Review dependency locks and relevant M0 artifact pins. | Provider and MCP selections remain M2 and M7. |
| D09 | Conservative provisional limits; measure capacity before tuning. | Owner reports 16 GB RAM, 8 logical CPUs and GTX 1650; 8 GB is a separate intended minimum target, not measured compatibility. |
| D10 | Preserve model confidence as an assertion about the original proposal; never fabricate confidence after a changed verdict. | Qualify official evaluator compatibility before M2 scoring. |

Runtime fencing mechanism, actual pinned artifacts, provider behavior and measured capacity remain unresolved. No runtime result, M0 completion or permission to start M1 follows from accepting the decisions.

## Owner-approved amendment to D07 · 2026-12-13

The original SastBench bundled-analyzer smoke and qualification of that analyzer's actual evaluator topology move from M0 to M6. Unresolved advisories in the mandatory DSPy dependencies require keeping the bundled-analyzer wheelhouse quarantined. The inert Q07 rehearsal and task compatibility smoke are M0 evidence for those specific boundaries.

The bundled-analyzer security gate remains open. Before any official evaluator execution, qualify the exact selected topology with reviewed artifacts, history and label exclusion, credential and connectivity restrictions, and scoped recovery and teardown. For the original bundled analyzer, this includes resolving the flagged dependencies and completing its topology tests before the five-finding smoke and any official measurement. M2 adapter-specific obligations and all other M0 acceptance criteria are unchanged.

## Owner-approved amendment: November generator feasibility · 2026-12-13

The owner approves a narrowly scoped M0 feasibility reproduction subject to all of the following:

- Resolve and review the full generator dependency profile; do not execute vulnerable or otherwise unreviewed dependencies.
- Use a pinned, hashed local Semgrep rule bundle. Do not resolve the mutable `p/security-audit` alias at execution time.
- Label the November 2026 reproduction **non-equivalent to the original published methodology** and record its exact source, date window, dependency, scanner and rule identities.
- Exclude its generated rows and any resulting measurements from official scoring and the held-out split.
- Preserve the original-methodology equivalence question as an unresolved research limitation.

This amendment authorizes only the feasibility reproduction after the dependency, artifact, rule and isolation gates pass. It does not authorize execution of the current flagged candidate lock, change the official evaluator or scoring protocol, or mark the one-month M0 criterion complete before a run produces verified output and provenance.
