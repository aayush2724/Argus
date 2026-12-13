# Architecture freeze candidate — qualification pending

Owner decisions D01–D10 and the November generator amendment are accepted as recorded in [ADR-004](ADR-004-execution-contracts.md); Revision 5 milestone dependencies remain in force, with only the owner-approved D07 bundled-analyzer smoke moved to M6. Documentation freeze candidate. JSON Schema/Pydantic parity and Mermaid rendering are verified; M0 itself remains open.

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
- [x] Complete shared process/artifact schemas and prove Pydantic/schema parity using shared positive/negative fixtures.
- [x] Render all 27 Mermaid diagrams with the temporary reviewed Node-free renderer profile; XML-parse every SVG. Renderer provenance limitations are disclosed in [contract validation](CONTRACT_VALIDATION.md).
- [x] Repair guest SFTP and prove bounded staging/teardown; seal the base and validate its disposable overlay.
- [x] Prove offline BusyBox, Q06 product and inert Q07 rehearsal isolation/cleanup; demonstrate single-controller, crash/reboot, takeover and late-start invariants with inert M0 probes. The qualified probes do not establish a production application transaction mechanism; stale-write integration remains M4.
- [ ] Complete the owner-approved non-equivalent generator feasibility slice. Protocol/payload/error compatibility, label/history exclusion, and the repository-family split passed. The original published-method equivalence question remains unresolved; see [dependency qualification](DEPENDENCIES.md#pinned-sastbench-generator-preflight).
- [x] Review app/engine uv locks and M0 artifact sources/digests; pass live PostgreSQL Compose and local CI/schema parity. Hosted CI dispatch remains pending. Provider-specific qualification belongs to M2; MCP packaging to M7.
- [ ] Measure host/guest peak memory, CPU, process counts, disk, scanner duration and GPU/model suitability; retain 8 GB as an independent unverified target.
- [ ] Verify evaluator handling of abstention with missing final confidence without inventing scores.

Critical open items: no production API/worker transaction boundary exists to test stale writes, and the exact D03 runtime mechanism remains an implementation choice despite successful inert qualification probes. The November generator cannot safely run until the updated Semgrep dependency metadata supports the fixed MCP and wcmatch releases and Git mining is isolated. Hosted CI has not been dispatched. The original bundled analyzer remains quarantined and its actual topology qualification is a pre-execution M6 gate under the accepted D07 amendment.

## Validation outcome

The 36 traceability mappings were reviewed for semantic ownership, failure coverage and milestone fit; gaps were strengthened in [TEST_STRATEGY](TEST_STRATEGY.md#semantic-traceability-review--2026-12-12). All 27 Mermaid blocks rendered and their SVG XML parsed; rendering also exposed and corrected Mermaid message punctuation. Canonical and shared JSON Schemas, fixtures and Pydantic parity passed the [validation procedure](CONTRACT_VALIDATION.md). See [M0 runtime qualification](M0_RUNTIME_QUALIFICATION.md) for runtime evidence and M4 boundaries.
