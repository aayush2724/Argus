# M1 deterministic scanner implementation plan

Status: ready for owner review. Implementation awaits approval. M0 feasibility is complete under the amended scope. G07 defines the scanner acceptance gate. [M0 evidence](../PROGRESS.md#amended-m0-acceptance-audit--2026-12-13) · [G07](PRE_IMPLEMENTATION_REVIEW.md#13-acceptance-matrix-and-milestone-handoffs)

## First implementation slice

Start in the standalone Python engine with one trusted inert Git fixture and a local approved source. Accept a full immutable commit ID. Export validated Git objects into a private per-scan snapshot, write a deterministic manifest of the exported contents, and seal it. Use that snapshot and its digest for any retry. The first review should show the commit input, snapshot manifest and rejection cases before connecting a scanner. [Snapshot and scanner design](LOW_LEVEL_DESIGN.md)

| Acceptance check | Expected evidence |
|---|---|
| Immutable input | The exact permitted commit exports. A symbolic ref, missing commit, unapproved source and invalid object type fail explicitly. Edits to the working tree after export cannot change the snapshot. |
| Safe export | Inert fixtures cover symlinks, reserved or escaping paths, unsupported Git entries, filesystem races and file/tree resource bounds. No repository commands, hooks, filters or submodules execute. The snapshot excludes history and untracked files. |
| Deterministic snapshot | Repeated export of the same commit yields the same manifest and content digest. Retry uses the same sealed snapshot. A failed export leaves no usable partial snapshot. |

## Next implementation slices

1. Run a pinned Semgrep artifact and a reviewed, hashed local rule profile through the qualified offline product boundary. Verify containment with inert inputs before scanning untrusted code. Acceptance requires the expected fixture hit and no hit on the negative control, no egress or host socket/credential access, bounded CPU/memory/processes/output/time, and scoped cleanup after cancellation, timeout or failure. Artifact or boundary mismatches fail closed.
2. Validate scanner output and normalize locations against the sealed snapshot. Shuffle and duplicate fixture input to prove stable finding IDs and deduplication. Surface exclusions, parse failures, limits and partial coverage, and check redaction of report and log canaries.
3. Expose the standalone scan CLI, basic reports and SARIF round trip. Replay the inert fixture and record the immutable manifest, scanner/rule pins, coverage and expected findings. Verify the CLI path with API, PostgreSQL and model providers absent.

Keep M1 within immutable input, bounded scanning and deterministic artifacts. Provider evaluation and the official adapter belong to M2, durable orchestration to M4, bundled-analyzer qualification to M6, and November generator feasibility to M8.
