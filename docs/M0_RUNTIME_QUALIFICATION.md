# M0 runtime qualification plan

Status: plan only. No candidate mechanism has passed these checks. Product and official-evaluator tool boundaries must be qualified separately. Full PostgreSQL worker/recovery implementation remains M4; use inert test processes for this M0 feasibility probe.

## Preconditions

1. Resolve the existing VM SFTP failure using the [VM runbook](../benchmarks/vm/README.md), and validate bounded transfer and confirmed guest exit before sealing. The current verifier's unbounded waits are a known blocker; prepare a bounded, reviewed procedure before relying on unattended execution. Preserve existing evidence.
2. Verify provenance, immutable platform/config identity and archive checksum of the BusyBox fixture. Stage only the reviewed bytes. Boot a disposable overlay with no host sockets/mounts and no NIC for the offline test.
3. Record host/guest/runtime versions, boot identity, fixture digests, namespace/mount/cgroup baselines, CPU/RAM/PID/disk/time caps, private runtime endpoint and exact owned-resource inventory. Do not touch existing host Docker contexts. Use synthetic files and fake credentials, no target repository code or provider calls.

## Inert ownership and crash probes

The chosen candidate must define an independently discoverable attempt identity, ownership check, bounded lifetime and precise evidence for absence. A label or reused PID alone is insufficient. Instrument synchronization barriers and inject process death at each boundary; do not rely on sleeps to manufacture a race.

| Probe | Procedure and required pass evidence |
|---|---|
| Q01 controller exclusivity | Start two inert controllers simultaneously, including two different eligible jobs. Exactly one owns the slot. Kill/partition the owner; the replacement does not launch until old runtime ownership is reconciled. |
| Q02 late-start prevention | Pause old controller before and after registration and immediately before spawn. Begin cleanup, let replacement verify and then release the delayed controller. No old analysis child may start or access the snapshot after cleanup is declared complete. Repeat across controller restart. |
| Q03 stale termination | Spawn an inert child, grandchild and any runtime-managed test container. Lose controller ownership and force expiry. Confirm exact identities are terminated, their process/container descendants absent and stale progress/authorization/publication rejected. Avoid signaling an unrelated process with a reused PID. |
| Q04 ownership and cleanup takeover | Interrupt cleanup, let its ownership expire, and continue with a new owner. An old cleanup actor cannot certify completion or schedule work after takeover. If absence is unprovable, quarantine the one slot and reject new work. |
| Q05 crash/reboot recovery | Crash before/after ownership registration, spawn and cleanup; repeat after guest reboot. Enumerate runtime objects independently of controller memory. A candidate that cannot discover or prevent late children fails. Record every stop result and wall time. |
| Q06 product isolation | Using a harmless fixture, inspect actual UID/GID mappings, mount and network namespaces, read-only snapshot/root, absence of sockets/credentials, capabilities and effective CPU/RAM/PID/disk bounds. Run local canaries and prove cleanup after success, failure, interruption and timeout. |
| Q07 evaluator topology | In the pinned official evaluator topology, prove labels/history/host sockets remain outside the analysis tools, and tool processes have no egress while the evaluator-facing component has only the connectivity needed. Repeat ownership and cleanup probes applicable to that topology. A VM or product-only pass does not establish this. |

Capture sanitized logs, versioned test harness, commands, synchronized event timeline, exact process/container/namespace identities, exit statuses, before/after inventory and artifact hashes. A timeout, unknown ownership, unexplained resource, failed denial canary or incomplete cleanup is a failed gate; do not treat a label, failed public connection or timeout alone as proof. Quarantine on uncertainty and do not silently fall back to the host daemon. Apply the same pass criteria to any alternative implementation mechanism.

After these probes, complete the original M0 evaluator bundled-agent smoke, one-month generator slice, grouping/payload/history parity, frozen repository-family split, reviewed locks and artifact pins, DB/CI readiness and shared contracts. No checkbox is complete solely because this plan exists.
