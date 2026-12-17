"""Pinned offline Semgrep execution against a sealed snapshot.

Invocation: the native ``semgrep-core`` engine only (no Python CLI, registry,
metrics, version check or network path), one job, explicit local rules and an
explicit target list. Prefilters are disabled so every submitted target is
actually parsed and parse failures are reported rather than hidden.

Sandbox contents (read-only unless noted): the verified artifact, the host
glibc loader/libc and ``uname`` (semgrep-core shells out to ``uname -s``), a
null CA trust anchor (semgrep-core refuses to start without a trust store; no
private key exists, so it can validate nothing), the hashed rule file, the
generated target list, the sealed snapshot and a bounded private ``/tmp``.
No network namespace uplink, credentials, host sockets or inherited environment.

Input integrity: the snapshot is re-verified against the trusted recorded
manifest digest immediately before launch. While the unit is held at its start
gate (mounts complete, payload not started) the parent verifies the sandbox's
own read-only view of the snapshot, the artifact and the rules through
``/proc/<pid>/root``, and checks the snapshot view is the verified directory
inode. The snapshot is verified again after the scan. Checksums detect change;
they do not prevent it: no workload has a write path to published snapshots,
but processes of the account that owns them remain possible writers until the
dedicated runtime account separates the two (see engine/README.md).

Execution limits come only from the caller's resolved execution configuration,
checked against its trusted digest; nothing stored with the snapshot is used.

Raw output is untrusted. Phase 1 only bounds it, checks its framing and derives
coverage; finding validation and normalization are Phase 2.
"""

import hashlib
import json
import os
import shutil
import stat
import tempfile
import threading
from dataclasses import asdict, dataclass
from enum import StrEnum
from pathlib import Path
from typing import Any

from argus.execution import IdentityMismatch, ResolvedExecution, current_identity
from argus.runtime.fixtures import UntrustedInput, require_fixture_content
from argus.runtime.identity import WorkloadIdentity
from argus.runtime.sandbox import (
    Bind,
    Outcome,
    PlacementError,
    ResourceLimits,
    SandboxError,
    SandboxSpec,
    run_bounded,
)
from argus.scanner.artifact import ArtifactError, verify_artifact
from argus.snapshot.errors import SnapshotError
from argus.snapshot.isolated import ingestion_execution
from argus.snapshot.seal import (
    IngestLimits,
    SealedSnapshot,
    canonical_json,
    verify_files_view,
    verify_snapshot,
)

_MiB = 1024 * 1024
_DATA = Path(__file__).resolve().parent / "data"
_SNAPSHOT = "/snapshot"
_EXECUTION_DOMAIN = b"argus.scan-execution.v1\0"
_ALLOWED_TOP_LEVEL = {"version", "results", "errors", "paths", "time", "engine_requested",
                      "interfile_languages_used", "skipped_rules", "rules_by_engine",
                      "profiling_results", "missed", "stats", "explanations", "skipped"}


@dataclass(frozen=True)
class RuleProfile:
    name: str
    rules_file: Path
    sha256: str
    analyzers: dict[str, str]  # file suffix -> semgrep analyzer


M0_CANARY_PROFILE = RuleProfile(
    name="argus-m0-canary",
    rules_file=_DATA / "argus-m0-canary.rules.json",
    sha256="10e785b82693c623560b11f1b8632458a6dedc82b7d6950e8a4669211840417d",
    analyzers={".py": "python"},
)
NULL_TRUST_ANCHOR = _DATA / "null-trust-anchor.crt"
NULL_TRUST_ANCHOR_SHA256 = "e16d5c11ed0906207664587f8fb06ad6d5da95c66430853d349681eddc76fc71"


@dataclass(frozen=True)
class ScannerLimits:
    """Scanner bounds from docs/CAPACITY_OPERATIONS.md."""

    runtime_seconds: int = 120
    memory_bytes: int = 1024 * _MiB
    tasks: int = 64
    cpu_percent: int = 100
    scratch_bytes: int = 128 * _MiB
    max_output_bytes: int = 16 * _MiB
    max_diagnostic_bytes: int = 1 * _MiB
    per_file_timeout_seconds: int = 30
    engine_memory_mib: int = 900  # semgrep-core's own clean-stop threshold, below MemoryMax
    max_targets: int = 100_000

    def __post_init__(self) -> None:
        for name, value in asdict(self).items():
            if type(value) is not int or value <= 0:
                raise ValueError(f"{name} must be a positive integer")
        if self.engine_memory_mib * _MiB >= self.memory_bytes:
            raise ValueError("engine memory threshold must stay below the cgroup limit")


def resolve_execution(ingest: IngestLimits | None = None,
                      scanner: ScannerLimits | None = None) -> ResolvedExecution:
    return ResolvedExecution(ingestion_execution(ingest or IngestLimits()),
                             asdict(scanner or ScannerLimits()), current_identity())


class ScanStatus(StrEnum):
    COMPLETED = "completed"
    INCOMPLETE = "incomplete"
    TIMEOUT = "timeout"
    CANCELLED = "cancelled"
    OOM = "oom"
    OUTPUT_LIMIT = "output_limit"
    FAILED = "failed"


class ScanError(Exception):
    """Scanning could not start or its runtime state could not be proven."""

    def __init__(self, code: str, detail: str) -> None:
        self.code = code
        super().__init__(f"{code}: {detail[:200]}")


@dataclass(frozen=True)
class ScanCoverage:
    targets: tuple[str, ...]
    scanned: tuple[str, ...]
    not_scanned: tuple[str, ...]
    errors: tuple[tuple[str, str], ...]  # (path or "", error type)
    unsupported_language: tuple[str, ...]
    snapshot_exclusions: int
    repository_suppressed_results: int


@dataclass(frozen=True)
class RawScanArtifact:
    status: ScanStatus
    execution_digest: str
    raw_output: bytes
    raw_output_sha256: str
    coverage: ScanCoverage | None
    exit_status: int | None
    unit: str
    effective: dict[str, str]
    diagnostics_tail: bytes
    memory_peak_bytes: int | None


def _sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with open(path, "rb") as handle:
        while chunk := handle.read(1 << 20):
            digest.update(chunk)
    return digest.hexdigest()


def _host_runtime() -> dict[str, Path]:
    """Locate the host glibc loader and libc actually mapped by this interpreter."""
    found: dict[str, Path] = {}
    with open("/proc/self/maps") as maps:
        for line in maps:
            path = line.rsplit(None, 1)[-1]
            name = os.path.basename(path)
            if name == "libc.so.6":
                found.setdefault("libc", Path(os.path.realpath(path)))
            elif name.startswith("ld-linux-x86-64.so"):
                found.setdefault("loader", Path(os.path.realpath(path)))
    uname = shutil.which("uname", path="/usr/bin:/bin")
    if uname is not None:
        found["uname"] = Path(os.path.realpath(uname))
    if set(found) != {"libc", "loader", "uname"}:
        raise ScanError("sandbox_unavailable", "host glibc loader, libc or uname not found")
    return found


def _check_pinned(path: Path, expected: str, what: str) -> None:
    mode = os.lstat(path).st_mode
    if not stat.S_ISREG(mode) or _sha256_file(path) != expected:
        raise ScanError("profile_invalid", f"{what} does not match its pinned hash")


def _targets(sealed: SealedSnapshot, profile: RuleProfile,
             limits: ScannerLimits) -> tuple[list[tuple[str, str]], list[str]]:
    eligible: list[tuple[str, str]] = []
    unsupported: list[str] = []
    for item in sealed.manifest["files"]:
        path = item["path"]
        analyzer = profile.analyzers.get(os.path.splitext(path)[1])
        if analyzer is None:
            unsupported.append(path)
        else:
            eligible.append((path, analyzer))
    if len(eligible) > limits.max_targets:
        raise ScanError("limit_exceeded", "too many scan targets")
    return eligible, unsupported


def _targets_document(targets: list[tuple[str, str]]) -> bytes:
    entries = [["CodeTarget", {"path": {"fpath": f"{_SNAPSHOT}/{path}", "ppath": f"/{path}"},
                               "analyzer": analyzer, "products": ["sast"]}]
               for path, analyzer in targets]
    return json.dumps(["Targets", entries]).encode()


def _argv(limits: ScannerLimits) -> tuple[str, ...]:
    return (
        "/opt/semgrep/semgrep-core",
        "-rules", "/scan/rules.json",
        "-targets", "/scan/targets.json",
        "-j", "1",
        "-timeout", str(limits.per_file_timeout_seconds),
        "-max_memory", str(limits.engine_memory_mib),
        "-no_filter_irrelevant_rules",
        "-no_filter_irrelevant_patterns",
        "-json_nodots",
    )


def _reject_duplicates(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
    result: dict[str, Any] = {}
    for key, value in pairs:
        if key in result:
            raise ValueError("duplicate key")
        result[key] = value
    return result


def _coverage(raw: bytes, targets: list[tuple[str, str]], unsupported: list[str],
              sealed: SealedSnapshot) -> ScanCoverage:
    """Strict framing check plus coverage. Raises ValueError for unusable output."""
    if not raw.startswith(b"{"):
        raise ValueError("output is not a bare JSON object")
    document = json.loads(raw.decode("utf-8"), object_pairs_hook=_reject_duplicates)
    if not isinstance(document, dict) or not set(document) <= _ALLOWED_TOP_LEVEL:
        raise ValueError("unexpected top-level fields")
    if document.get("version") != "1.189.0":
        raise ValueError("unexpected scanner version")
    results, errors, paths = document["results"], document["errors"], document["paths"]
    if not isinstance(results, list) or not isinstance(errors, list) \
            or not isinstance(paths, dict) or not isinstance(paths.get("scanned"), list):
        raise TypeError("missing results, errors or scanned paths")
    submitted = {path for path, _ in targets}
    prefix = f"{_SNAPSHOT}/"
    scanned: set[str] = set()
    for entry in paths["scanned"]:
        if not isinstance(entry, str) or not entry.startswith(prefix) \
                or entry[len(prefix):] not in submitted:
            raise ValueError("scanned path outside the submitted targets")
        scanned.add(entry[len(prefix):])
    error_list: list[tuple[str, str]] = []
    for error in errors:
        if not isinstance(error, dict):
            raise TypeError("malformed error entry")
        location = error.get("location") if isinstance(error.get("location"), dict) else {}
        path = location.get("path", "") if isinstance(location, dict) else ""
        rel = path[len(prefix):] if isinstance(path, str) and path.startswith(prefix) else ""
        kind = error.get("error_type")
        label = kind[0] if isinstance(kind, list) and kind and isinstance(kind[0], str) \
            else str(kind)
        error_list.append((rel, label[:64]))
    suppressed = sum(1 for result in results if isinstance(result, dict)
                     and isinstance(result.get("extra"), dict)
                     and result["extra"].get("is_ignored") is True)
    return ScanCoverage(
        targets=tuple(sorted(submitted)),
        scanned=tuple(sorted(scanned)),
        not_scanned=tuple(sorted(submitted - scanned)),
        errors=tuple(sorted(error_list)),
        unsupported_language=tuple(sorted(unsupported)),
        snapshot_exclusions=len(sealed.manifest["exclusions"]),
        repository_suppressed_results=suppressed,
    )


_STATUS = {Outcome.TIMEOUT: ScanStatus.TIMEOUT, Outcome.CANCELLED: ScanStatus.CANCELLED,
           Outcome.OOM: ScanStatus.OOM, Outcome.OUTPUT_LIMIT: ScanStatus.OUTPUT_LIMIT,
           Outcome.FAILED: ScanStatus.FAILED}


def _resolve_limits(execution: ResolvedExecution, expected_digest: str
                    ) -> tuple[ScannerLimits, IngestLimits, WorkloadIdentity]:
    if execution.digest() != expected_digest:
        raise ScanError("execution_config_invalid",
                        "resolved execution configuration differs from its recorded digest")
    try:
        scanner = ScannerLimits(**execution.scanner)
        ingest = IngestLimits(**execution.ingestion["limits"])
    except (TypeError, ValueError, KeyError):
        raise ScanError("execution_config_invalid", "malformed execution configuration") from None
    if execution.ingestion != ingestion_execution(ingest):
        raise ScanError("execution_config_invalid",
                        "ingestion runtime bounds differ from the enforced bounds")
    try:
        identity = execution.enforced_identity()
    except IdentityMismatch as exc:
        raise ScanError("execution_config_invalid", str(exc)) from None
    except SandboxError as exc:
        raise ScanError("sandbox_unavailable", str(exc)) from None
    return scanner, ingest, identity


def _snapshot(snapshots_root: Path, scan_id: str, expected_manifest_digest: str,
              ingest: IngestLimits) -> SealedSnapshot:
    try:
        return verify_snapshot(snapshots_root, scan_id, expected_manifest_digest, ingest)
    except SnapshotError as exc:
        raise ScanError("snapshot_invalid", f"{exc.code.value}: {exc.detail}") from None


def _identity(path: Path) -> tuple[int, int]:
    st = os.stat(path)
    return st.st_dev, st.st_ino


def run_semgrep(snapshots_root: Path, scan_id: str, expected_manifest_digest: str,
                execution: ResolvedExecution, expected_execution_digest: str,
                artifact_root: Path, profile: RuleProfile = M0_CANARY_PROFILE,
                cancel: threading.Event | None = None) -> RawScanArtifact:
    """Scan one sealed snapshot. Fails closed on any unverifiable input or runtime state."""
    limits, ingest, workload = _resolve_limits(execution, expected_execution_digest)
    _check_pinned(profile.rules_file, profile.sha256, "rule profile")
    _check_pinned(NULL_TRUST_ANCHOR, NULL_TRUST_ANCHOR_SHA256, "trust anchor")
    sealed = _snapshot(snapshots_root, scan_id, expected_manifest_digest, ingest)
    try:
        require_fixture_content(sealed.content_digest)  # host runtime: trusted fixtures only
    except UntrustedInput as exc:
        raise ScanError("untrusted_requires_vm", str(exc)) from None
    files_identity = _identity(sealed.files_root)
    try:
        identity = verify_artifact(artifact_root)
    except ArtifactError as exc:
        raise ScanError("artifact_invalid", str(exc)) from None
    host = _host_runtime()
    targets, unsupported = _targets(sealed, profile, limits)
    argv = _argv(limits)

    document = {
        "snapshot": {"content_digest": sealed.content_digest,
                     "manifest_digest": sealed.manifest_digest},
        "execution_config": {"digest": expected_execution_digest, **execution.document()},
        "scanner": asdict(identity),
        "rules": {"profile": profile.name, "sha256": profile.sha256},
        "trust_anchor_sha256": NULL_TRUST_ANCHOR_SHA256,
        "host_runtime": {name: _sha256_file(path) for name, path in sorted(host.items())},
        "invocation": list(argv),
    }
    execution_digest = "sha256:" + hashlib.sha256(
        _EXECUTION_DOMAIN + canonical_json(document)).hexdigest()

    def check_view(root: Path) -> None:
        """Verify what the held sandbox will read, through its own mount namespace."""
        view = root / _SNAPSHOT.lstrip("/")
        if _identity(view) != files_identity:
            raise ScanError("snapshot_invalid", "mounted snapshot is not the verified directory")
        try:
            verify_files_view(view, sealed.manifest, ingest)
        except SnapshotError as exc:
            raise ScanError("snapshot_invalid", f"mounted view: {exc.detail}") from None
        try:
            if verify_artifact(root / "opt/semgrep") != identity:
                raise ArtifactError("mounted artifact identity differs")
        except ArtifactError as exc:
            raise ScanError("artifact_invalid", f"mounted view: {exc}") from None
        _check_pinned(root / "scan/rules.json", profile.sha256, "mounted rule profile")

    inputs = Path(tempfile.mkdtemp(prefix="argus-scan-inputs-"))
    try:
        (inputs / "targets.json").write_bytes(_targets_document(targets))
        (inputs / "targets.json").chmod(0o444)
        inputs.chmod(0o555)
        spec = SandboxSpec(
            kind="scan",
            identity=workload,
            argv=argv,
            limits=ResourceLimits(
                memory_bytes=limits.memory_bytes, tasks=limits.tasks,
                cpu_percent=limits.cpu_percent, runtime_seconds=limits.runtime_seconds,
                scratch_bytes=limits.scratch_bytes, max_stdout_bytes=limits.max_output_bytes,
                max_stderr_bytes=limits.max_diagnostic_bytes),
            binds=(
                Bind(artifact_root, "/opt/semgrep"),
                Bind(host["loader"], "/lib64/ld-linux-x86-64.so.2"),
                Bind(host["libc"], "/opt/host-glibc/libc.so.6"),
                Bind(host["uname"], "/usr/bin/uname"),
                Bind(NULL_TRUST_ANCHOR, "/etc/ssl/certs/ca-certificates.crt"),
                Bind(profile.rules_file, "/scan/rules.json"),
                Bind(inputs / "targets.json", "/scan/targets.json"),
                Bind(sealed.files_root, _SNAPSHOT),
            ),
            env={"LD_LIBRARY_PATH": "/opt/host-glibc"},
        )
        try:
            result = run_bounded(spec, cancel, before_start=check_view)
        except PlacementError as exc:
            raise ScanError("isolation_failure", str(exc)) from None
        except SandboxError as exc:
            raise ScanError("sandbox_unavailable", str(exc)) from None
    finally:
        inputs.chmod(0o700)
        shutil.rmtree(inputs)
    if not result.cleanup.proven:
        raise ScanError("cleanup_unproven", result.unit)
    # Post-scan: the scanned snapshot must still be the verified one.
    after = _snapshot(snapshots_root, scan_id, expected_manifest_digest, ingest)
    if _identity(after.files_root) != files_identity:
        raise ScanError("snapshot_invalid", "snapshot directory replaced during the scan")

    raw = result.stdout
    coverage: ScanCoverage | None = None
    if result.outcome is Outcome.COMPLETED:
        try:
            coverage = _coverage(raw, targets, unsupported, sealed)
        except (ValueError, KeyError, TypeError, UnicodeDecodeError):
            status = ScanStatus.FAILED
        else:
            status = (ScanStatus.INCOMPLETE if coverage.not_scanned or coverage.errors
                      else ScanStatus.COMPLETED)
    else:
        status = _STATUS[result.outcome]
    return RawScanArtifact(
        status=status,
        execution_digest=execution_digest,
        raw_output=raw,
        raw_output_sha256=hashlib.sha256(raw).hexdigest(),
        coverage=coverage,
        exit_status=result.exit_status,
        unit=result.unit,
        effective=dict(result.effective),
        diagnostics_tail=result.stderr_tail,
        memory_peak_bytes=result.memory_peak_bytes,
    )
