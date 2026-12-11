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
| D07 | Qualify runtime isolation independently for product and evaluator topologies. | M0; no runtime backend is approved by this ADR. |
| D08 | Review dependency locks and relevant M0 artifact pins. | Provider and MCP selections remain M2 and M7. |
| D09 | Conservative provisional limits; measure capacity before tuning. | Owner reports 16 GB RAM, 8 logical CPUs and GTX 1650; 8 GB is a separate intended minimum target, not measured compatibility. |
| D10 | Preserve model confidence as an assertion about the original proposal; never fabricate confidence after a changed verdict. | Qualify official evaluator compatibility before M2 scoring. |

Runtime fencing mechanism, actual pinned artifacts, provider behavior and measured capacity remain unresolved. No runtime result, M0 completion or permission to start M1 follows from accepting the decisions.
