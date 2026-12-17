"""Run snapshot ingestion inside the bounded host runtime.

Approved ingestion bounds (CAPACITY_OPERATIONS): 60 s wall time (plus a short
unit backstop), 1 CPU, 256 MiB memory without swap, 32 tasks. The worker sees
only ``/usr`` and the interpreter prefix (read-only), the engine package
(read-only) and the approved source root (read-only). It has no writable host
path at all: only its size-bounded private ``/tmp`` (tmpfs) is writable. It has
no network, credentials, host sockets or inherited environment.

The worker relays raw Git objects on stdout (``argus.snapshot.relay``). The
parent spools them to a file capped at ``stream_cap(limits)`` (overflow stops
the unit), then, after the unit's cleanup is proven, verifies every object
against the hash chain anchored at the approved commit ID, applies every
admission rule, classifies and writes the snapshot itself, publishes it with
``RENAME_NOREPLACE`` and verifies it against the digest it computed.

Disk bounds: before starting, the snapshots root must have free space for the
capped spool plus the largest permitted snapshot; the worker cannot write to
the host; everything the parent writes is bounded by the verified limits.
"""

import json
import os
import sys
import tempfile
import threading
from collections.abc import Callable
from dataclasses import asdict
from pathlib import Path

import argus
from argus.execution import IdentityMismatch, ResolvedExecution
from argus.runtime.fixtures import UntrustedInput, require_fixture_commit
from argus.runtime.identity import WorkloadIdentity
from argus.runtime.sandbox import (
    Bind,
    Outcome,
    PlacementError,
    ResourceLimits,
    RunResult,
    SandboxError,
    SandboxSpec,
    host_usr_symlinks,
    run_bounded,
)
from argus.snapshot.errors import SnapshotError, SnapshotErrorCode
from argus.snapshot.git_source import SourcePolicy
from argus.snapshot.relay import build_from_relay, free_bytes, stream_cap
from argus.snapshot.seal import (
    IngestLimits,
    SealedSnapshot,
    SnapshotRequest,
    _canonical_scan_id,
    check_output_root,
    discard_staging,
    load_sealed_snapshot,
    lock_staging,
    publish_staging,
    verify_sealed,
)

_MiB = 1024 * 1024
INGESTION_MEMORY_BYTES = 256 * _MiB
INGESTION_TASKS = 32
INGESTION_CPU_PERCENT = 100
INGESTION_SCRATCH_BYTES = 16 * _MiB
INGESTION_BACKSTOP_SECONDS = 5
_ENGINE_MOUNT = "/opt/argus-engine"
_BOOT = (f"import sys; sys.path.insert(0, {_ENGINE_MOUNT!r}); "
         "from argus.snapshot.worker import main; raise SystemExit(main())")


def _interpreter() -> tuple[str, list[Bind]]:
    executable = os.path.realpath(sys.executable)
    prefix = os.path.realpath(sys.base_prefix)
    binds = [Bind(Path("/usr"), "/usr")]
    if not prefix.startswith("/usr/") and prefix != "/usr":
        binds.append(Bind(Path(prefix), prefix))
    if not executable.startswith((prefix + "/", "/usr/")):
        raise SnapshotError(SnapshotErrorCode.SANDBOX_UNAVAILABLE,
                            "interpreter outside its prefix")
    return executable, binds


def ingestion_execution(limits: IngestLimits) -> dict[str, object]:
    """Resolved ingestion execution configuration (part of the execution digest)."""
    return {
        "limits": asdict(limits),
        "runtime": {"memory_bytes": INGESTION_MEMORY_BYTES, "tasks": INGESTION_TASKS,
                    "cpu_percent": INGESTION_CPU_PERCENT,
                    "scratch_bytes": INGESTION_SCRATCH_BYTES,
                    "backstop_seconds": INGESTION_BACKSTOP_SECONDS},
    }


def required_free_bytes(limits: IngestLimits) -> int:
    """Disk the parent may use for one ingestion: the capped spool plus the snapshot."""
    return stream_cap(limits) + limits.max_total_bytes + limits.max_manifest_bytes


def ingestion_spec(source_root: Path, spool: Path, request: SnapshotRequest,
                   limits: IngestLimits, identity: WorkloadIdentity) -> SandboxSpec:
    """No writable host bind; stdout is spooled by the parent to ``spool`` under a hard cap."""
    executable, binds = _interpreter()
    binds += [
        Bind(Path(argus.__file__).resolve().parent, f"{_ENGINE_MOUNT}/argus"),
        Bind(source_root, str(source_root)),
    ]
    payload = {"source_id": request.source_id, "source_root": str(source_root),
               "scan_id": request.scan_id, "commit": request.commit,
               "limits": asdict(limits)}
    return SandboxSpec(
        kind="ingest",
        identity=identity,
        argv=(executable, "-I", "-S", "-c", _BOOT),
        limits=ResourceLimits(
            memory_bytes=INGESTION_MEMORY_BYTES, tasks=INGESTION_TASKS,
            cpu_percent=INGESTION_CPU_PERCENT,
            runtime_seconds=limits.wall_seconds + INGESTION_BACKSTOP_SECONDS,
            scratch_bytes=INGESTION_SCRATCH_BYTES, max_stdout_bytes=stream_cap(limits),
            max_stderr_bytes=64 * 1024),
        binds=tuple(binds),
        symlinks=host_usr_symlinks(),
        stdin=json.dumps(payload).encode(),
        stdout_file=spool,
    )


_FAILURES = {
    Outcome.TIMEOUT: (SnapshotErrorCode.LIMIT_EXCEEDED, "ingestion wall time"),
    Outcome.OOM: (SnapshotErrorCode.LIMIT_EXCEEDED, "ingestion memory"),
    Outcome.CANCELLED: (SnapshotErrorCode.CANCELLED, "ingestion cancelled"),
    Outcome.OUTPUT_LIMIT: (SnapshotErrorCode.LIMIT_EXCEEDED, "relay stream cap"),
    Outcome.FAILED: (SnapshotErrorCode.ISOLATION_FAILURE, "worker failed"),
}


def ingestion_limits(execution: ResolvedExecution,
                     expected_execution_digest: str) -> IngestLimits:
    """Limits from the trusted configuration; refuses a digest or runtime-bound mismatch."""
    if not execution.matches(expected_execution_digest):
        raise SnapshotError(SnapshotErrorCode.EXECUTION_CONFIG_INVALID,
                            "execution configuration differs from its recorded digest")
    try:
        limits = IngestLimits(**execution.ingestion["limits"])
    except (TypeError, ValueError, KeyError):
        raise SnapshotError(SnapshotErrorCode.EXECUTION_CONFIG_INVALID,
                            "malformed ingestion configuration") from None
    if execution.ingestion != ingestion_execution(limits):
        raise SnapshotError(SnapshotErrorCode.EXECUTION_CONFIG_INVALID,
                            "ingestion runtime bounds differ from the enforced bounds")
    return limits


def enforced_identity(execution: ResolvedExecution) -> WorkloadIdentity:
    """The recorded workload identity, only if this deployment enforces it."""
    try:
        return execution.enforced_identity()
    except IdentityMismatch as exc:
        raise SnapshotError(SnapshotErrorCode.EXECUTION_CONFIG_INVALID, str(exc)) from None
    except SandboxError as exc:
        raise SnapshotError(SnapshotErrorCode.SANDBOX_UNAVAILABLE, str(exc)) from None


def seal_snapshot_isolated(
    policy: SourcePolicy, request: SnapshotRequest, snapshots_root: Path,
    execution: ResolvedExecution, expected_execution_digest: str, *,
    expected_manifest_digest: str | None = None,
    cancel: threading.Event | None = None,
    on_run: Callable[[RunResult], None] | None = None,
) -> SealedSnapshot:
    """Isolated equivalent of ``seal_snapshot``; fails closed without the sandbox.

    Every limit comes from the trusted resolved execution configuration, which
    must match its recorded digest before anything is created.
    """
    limits = ingestion_limits(execution, expected_execution_digest)
    identity = enforced_identity(execution)
    try:
        require_fixture_commit(request.commit)  # host runtime: trusted fixtures only
    except UntrustedInput as exc:
        raise SnapshotError(SnapshotErrorCode.UNTRUSTED_REQUIRES_VM, str(exc)) from None
    _canonical_scan_id(request.scan_id)
    check_output_root(snapshots_root)
    if request.source_id not in policy.sources:
        raise SnapshotError(SnapshotErrorCode.UNAPPROVED_SOURCE, "source is not approved")
    source_root = policy.sources[request.source_id]
    if (not source_root.is_absolute() or os.path.islink(source_root)
            or os.path.realpath(source_root) != os.path.normpath(source_root)):
        raise SnapshotError(SnapshotErrorCode.UNAPPROVED_SOURCE,
                            "source root is not a real directory")
    if os.path.lexists(snapshots_root / request.scan_id):
        if expected_manifest_digest is None:
            raise SnapshotError(SnapshotErrorCode.SNAPSHOT_CONFLICT,
                                "scan already sealed; retry requires the recorded digest")
        return load_sealed_snapshot(policy, request, snapshots_root, expected_manifest_digest,
                                    limits)

    if free_bytes(snapshots_root) < required_free_bytes(limits):
        raise SnapshotError(SnapshotErrorCode.OUTPUT_FAILURE,
                            "insufficient free space for a bounded ingestion")
    spool_dir = tempfile.mkdtemp(prefix=f".staging-{request.scan_id}-", dir=snapshots_root)
    build_dir: str | None = None
    locks = [lock_staging(spool_dir)]
    published = False
    try:
        spec = ingestion_spec(source_root, Path(spool_dir) / "objects", request, limits,
                              identity)
        try:
            result = run_bounded(spec, cancel)
        except PlacementError as exc:
            raise SnapshotError(SnapshotErrorCode.ISOLATION_FAILURE, str(exc)) from None
        except SandboxError as exc:
            raise SnapshotError(SnapshotErrorCode.SANDBOX_UNAVAILABLE, str(exc)) from None
        if on_run is not None:
            on_run(result)
        if not result.cleanup.proven:
            raise SnapshotError(SnapshotErrorCode.ISOLATION_FAILURE, "worker cleanup not proven")
        if result.outcome is Outcome.OUTPUT_LIMIT:
            raise SnapshotError(SnapshotErrorCode.LIMIT_EXCEEDED, "relay stream cap")
        if result.outcome is not Outcome.COMPLETED:
            code, detail = _FAILURES[result.outcome]
            raise SnapshotError(code, detail)

        build_dir = tempfile.mkdtemp(prefix=f".staging-{request.scan_id}-", dir=snapshots_root)
        locks.append(lock_staging(build_dir))
        _body, digest = build_from_relay(Path(spool_dir) / "objects", build_dir, request, limits)
        publish_staging(build_dir, snapshots_root, request.scan_id)
        published = True
    except OSError as exc:
        raise SnapshotError(SnapshotErrorCode.OUTPUT_FAILURE,
                            f"filesystem error ({exc.strerror or 'unknown'})") from None
    finally:
        for fd in locks:
            os.close(fd)
        discard_staging(spool_dir)  # parent-owned only: the worker never had access to it
        if build_dir is not None and not published:
            discard_staging(build_dir)

    # Independent verification of the published snapshot against the digest computed here.
    sealed = verify_sealed(policy, request, snapshots_root, limits,
                           expected_manifest_digest=digest)
    return SealedSnapshot(sealed.scan_id, sealed.content_digest, sealed.manifest_digest,
                          sealed.files_root, sealed.manifest, reused=False)
