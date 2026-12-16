# Argus engine

The Python analysis engine runs independently of the application. Scanning and triage are future milestones.

Use Python 3.13 or newer and [uv](https://docs.astral.sh/uv/). From this directory, run these commands after a reviewed `uv.lock` is available:

```sh
uv sync --locked --no-build --no-python-downloads
uv run --locked --no-sync python -m argus status
uv run --locked --no-sync ruff check .
uv run --locked --no-sync mypy argus
```

The Typer entry point reports scaffold status without the web app, worker or database. Run tests with `uv run --locked --no-sync python -m pytest`.

## Immutable snapshots (M1 Phase 1, slice 1)

`argus.snapshot.seal_snapshot` exports one full commit ID from an operator-approved local Git source into `<snapshots_root>/<scan_id>/` (`manifest.json` + read-only `files/`). Only object-reading plumbing runs (`rev-parse`, `cat-file --batch`, `ls-tree`) with a fresh environment, no system/global config, no replace objects, no lazy fetch and no hooks. Symlinks, gitlinks, `.git` aliases, traversal, control characters, backslashes, invalid UTF-8 and case/NFC collisions reject the whole export. Binary, non-UTF-8 and oversized files are listed as exclusions. Retries use `load_sealed_snapshot`, which re-verifies every hash; a missing or corrupt sealed snapshot is terminal.

| Bound (`IngestLimits`) | Default | Source |
|---|---|---|
| Tree entries | 100,000 | CAPACITY_OPERATIONS |
| Total blob bytes | 512 MiB | CAPACITY_OPERATIONS |
| Readable text file | 2 MiB (larger files excluded) | CAPACITY_OPERATIONS |
| Manifest | 16 MiB | CAPACITY_OPERATIONS |
| Ingestion wall time | 60 s | CAPACITY_OPERATIONS |
| Path bytes / depth | 1,024 / 64 | Proposed, pending owner review |

Limits are part of the snapshot digest, so changing a limit changes the snapshot identity.

Known ingestion security limitations (open M1 work, not passed gates):

- Ingestion runs in the engine process. The isolated ingestion process bounds (256 MiB, 32 PIDs, 1 CPU) from CAPACITY_OPERATIONS are not yet enforced.
- Snapshot immutability currently relies on file modes and digest re-verification. Read-only mounts for consumers arrive with the scanner boundary.
- A process killed mid-export leaves an unusable `.staging-*` directory. It is never reused as a snapshot, but no scoped cleanup removes it yet.
- Symlinks inside the source's `objects/pack` directory are not inspected.
- The recorded digest is supplied by the caller. Persisting it once under an attempt fence is M4 work.
- Hardening relies on Git ≥ 2.36 (`cat-file --batch-command`). `GIT_NO_LAZY_FETCH` needs Git ≥ 2.44; older Git ignores it, and `protocol.allow=never` still blocks transport.

The [benchmark helpers](../benchmarks/SMOKE.md) run separately from the application. See [dependency locking](../docs/DEPENDENCIES.md).
