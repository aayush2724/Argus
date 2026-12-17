"""Pinned offline Semgrep integration.

Live tests need the bounded runtime and the installed artifact (see engine/README.md):
``ARGUS_SEMGREP_ARTIFACT`` or ``~/.local/share/argus/scanner/semgrep-1.189.0``.
"""

import hashlib
import json
import os
import shutil
import subprocess
import threading
import uuid
from collections.abc import Iterator
from pathlib import Path

import pytest

from argus.execution import ResolvedExecution
from argus.runtime.sandbox import run_bounded, sandbox_available, session_environment
from argus.scanner import artifact, semgrep
from argus.scanner.artifact import ArtifactError, verify_artifact
from argus.scanner.semgrep import (
    M0_CANARY_PROFILE,
    RawScanArtifact,
    RuleProfile,
    ScanError,
    ScannerLimits,
    ScanStatus,
    _coverage,
    resolve_execution,
    run_semgrep,
)
from argus.snapshot import (
    IngestLimits,
    SealedSnapshot,
)
from tests.host_fixtures import SCAN_FIXTURE, SCAN_FIXTURES, sealed_scan_fixture
from tests.livegate import live_gate

ARTIFACT = Path(os.environ.get("ARGUS_SEMGREP_ARTIFACT",
                               Path.home() / ".local/share/argus/scanner/semgrep-1.189.0"))
SANDBOX = sandbox_available()
live = live_gate(None if SANDBOX is None and ARTIFACT.is_dir() else
                 f"sandbox: {SANDBOX or 'ok'}; artifact present: {ARTIFACT.is_dir()}")

FIXTURE = SCAN_FIXTURE
_sealed = sealed_scan_fixture


def _root(sealed: SealedSnapshot) -> Path:
    return sealed.files_root.parent.parent


def scan(sealed: SealedSnapshot, execution: ResolvedExecution | None = None, *,
         artifact_root: Path = ARTIFACT, profile: RuleProfile = M0_CANARY_PROFILE,
         cancel: threading.Event | None = None) -> RawScanArtifact:
    """Scan with the trusted recorded digests the M4 attempt record will hold."""
    execution = execution or resolve_execution()
    return run_semgrep(_root(sealed), sealed.scan_id, sealed.manifest_digest, execution,
                       execution.digest(), artifact_root, profile, cancel)


def _scanner(**limits: int) -> ResolvedExecution:
    return resolve_execution(scanner=ScannerLimits(**limits))


def _results(raw: bytes) -> list[tuple[str, str, bool]]:
    return sorted((r["check_id"], r["path"], r["extra"]["is_ignored"])
                  for r in json.loads(raw)["results"])


# ------------------------------------------------------------ artifact verification (CI-safe)


@pytest.fixture
def fake_artifact(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    root = tmp_path / "artifact"
    (root / "libs").mkdir(parents=True)
    files = {"semgrep-core": b"core", "libs/libz.so.1": b"z"}
    for rel, data in files.items():
        (root / rel).write_bytes(data)
        (root / rel).chmod(0o444)
    monkeypatch.setattr(artifact, "ARTIFACT_FILES",
                        {rel: hashlib.sha256(data).hexdigest() for rel, data in files.items()})
    (root / "libs").chmod(0o555)
    root.chmod(0o555)
    return root


def _writable(path: Path) -> None:
    path.chmod(path.stat().st_mode | 0o200)


def test_fake_artifact_verifies(fake_artifact: Path) -> None:
    assert verify_artifact(fake_artifact).version == "1.189.0"


@pytest.mark.parametrize("tamper", ["modify", "extra", "missing", "symlink", "writable"])
def test_artifact_tampering_rejected(fake_artifact: Path, tamper: str) -> None:
    libs = fake_artifact / "libs"
    _writable(fake_artifact)
    _writable(libs)
    target = libs / "libz.so.1"
    if tamper == "modify":
        _writable(target)
        target.write_bytes(b"evil")
        target.chmod(0o444)
    elif tamper == "extra":
        (libs / "libevil.so").write_bytes(b"")
        (libs / "libevil.so").chmod(0o444)
    elif tamper == "missing":
        target.unlink()
    elif tamper == "symlink":
        target.unlink()
        target.symlink_to("/usr/lib/libz.so.1")
    else:
        target.chmod(0o644)
    libs.chmod(0o555)
    fake_artifact.chmod(0o555)
    with pytest.raises(ArtifactError):
        verify_artifact(fake_artifact)


def test_missing_or_writable_artifact_root(tmp_path: Path, fake_artifact: Path) -> None:
    with pytest.raises(ArtifactError):
        verify_artifact(tmp_path / "absent")
    _writable(fake_artifact)
    with pytest.raises(ArtifactError):
        verify_artifact(fake_artifact)


def test_pinned_manifest_covers_semgrep_core() -> None:
    assert artifact.ARTIFACT_FILES["semgrep-core"].startswith("08a0973339b6")  # M0 canary binary
    assert len(artifact.ARTIFACT_FILES) == 27


def test_tampered_rule_profile_refused_before_start(tmp_path: Path) -> None:
    rules = tmp_path / "rules.json"
    rules.write_bytes(M0_CANARY_PROFILE.rules_file.read_bytes() + b" ")
    profile = RuleProfile("tampered", rules, M0_CANARY_PROFILE.sha256, {".py": "python"})
    sealed = _sealed(tmp_path, {"a.py": "x = 1\n"})
    with pytest.raises(ScanError, match="profile_invalid"):
        scan(sealed, artifact_root=tmp_path / "unused", profile=profile)


def test_execution_config_must_match_its_recorded_digest(tmp_path: Path) -> None:
    sealed = _sealed(tmp_path, {"a.py": "x = 1\n"})
    trusted = resolve_execution()
    recorded = trusted.digest()
    tampered = ResolvedExecution(trusted.ingestion, {**trusted.scanner, "runtime_seconds": 9999},
                                 trusted.identity)
    with pytest.raises(ScanError, match="execution_config_invalid"):
        run_semgrep(_root(sealed), sealed.scan_id, sealed.manifest_digest, tampered, recorded,
                    tmp_path / "unused")
    stretched = resolve_execution(IngestLimits(wall_seconds=7))
    assert stretched.digest() != recorded  # the timeout is execution identity ...
    assert stretched.ingestion["limits"]["wall_seconds"] == 7
    malformed = ResolvedExecution({"limits": {"bogus": 1}}, trusted.scanner, trusted.identity)
    with pytest.raises(ScanError, match="execution_config_invalid"):
        run_semgrep(_root(sealed), sealed.scan_id, sealed.manifest_digest, malformed,
                    malformed.digest(), tmp_path / "unused")


def test_snapshot_reverified_against_recorded_digest_before_scan(tmp_path: Path) -> None:
    sealed = _sealed(tmp_path, {"a.py": "x = 1\n"})
    execution = resolve_execution()
    with pytest.raises(ScanError, match="snapshot_invalid"):
        run_semgrep(_root(sealed), sealed.scan_id, "sha256:" + "0" * 64, execution,
                    execution.digest(), tmp_path / "unused")
    target = sealed.files_root / "a.py"
    target.chmod(0o644)
    target.write_text("x = 2\n")
    with pytest.raises(ScanError, match="snapshot_invalid"):
        scan(sealed, artifact_root=tmp_path / "unused")


def test_scanner_limits_validation() -> None:
    assert ScannerLimits().memory_bytes == 1024 * 1024 * 1024
    with pytest.raises(ValueError):
        ScannerLimits(memory_bytes=512 * 1024 * 1024, engine_memory_mib=600)
    with pytest.raises(ValueError):
        ScannerLimits(tasks=0)


# ------------------------------------------------------------ output framing (CI-safe)


def _raw(**overrides: object) -> bytes:
    document: dict[str, object] = {"version": "1.189.0", "results": [], "errors": [],
                                   "paths": {"scanned": ["/snapshot/a.py"]}}
    document.update(overrides)
    return json.dumps(document).encode()


@pytest.mark.parametrize("raw", [
    b".\n" + _raw(),                                   # progress prefix is not stripped
    _raw(version="1.0.0"),
    _raw(paths={"scanned": ["/snapshot/b.py"]}),       # not a submitted target
    _raw(paths={"scanned": ["/etc/passwd"]}),
    _raw(unexpected=True),
    b'{"version":"1.189.0","version":"1.189.0","results":[],"errors":[],"paths":{"scanned":[]}}',
    b"[]",
])
def test_unusable_output_rejected(raw: bytes, tmp_path: Path) -> None:
    sealed = _sealed(tmp_path, {"a.py": "x = 1\n"})
    with pytest.raises((ValueError, KeyError, TypeError)):
        _coverage(raw, [("a.py", "python")], [], sealed)


def test_unscanned_target_is_reported(tmp_path: Path) -> None:
    sealed = _sealed(tmp_path, {"a.py": "x = 1\n", "b.py": "y = 2\n"})
    coverage = _coverage(_raw(), [("a.py", "python"), ("b.py", "python")], [], sealed)
    assert coverage.not_scanned == ("b.py",)


# ------------------------------------------------------------ live acceptance


def _state(unit: str) -> str:
    done = subprocess.run(["systemctl", "--user", "show", "--property=ActiveState", "--", unit],
                          env=session_environment(), capture_output=True, text=True, check=False)
    return done.stdout.strip().partition("=")[2]


@pytest.fixture(scope="module")
def control_unit() -> Iterator[str]:
    if SANDBOX is not None or not ARTIFACT.is_dir():
        pytest.skip("live scanner prerequisites unavailable")
    unit = f"argus-control-{uuid.uuid4()}.service"
    subprocess.run(["systemd-run", "--user", "--quiet", f"--unit={unit}",
                    "--property=RuntimeMaxSec=600", "/usr/bin/sleep", "600"],
                   env=session_environment(), check=True)
    yield unit
    assert _state(unit) == "active", "unrelated control unit was disturbed"
    subprocess.run(["systemctl", "--user", "stop", "--", unit], env=session_environment(),
                   check=True)


@pytest.fixture
def big(tmp_path: Path) -> SealedSnapshot:
    return _sealed(tmp_path, SCAN_FIXTURES["semgrep large input (timeout, memory, cancellation)"])


@live
def test_positive_and_negative_fixtures(control_unit: str, tmp_path: Path) -> None:
    sealed = _sealed(tmp_path, FIXTURE)
    result = scan(sealed)
    assert result.status is ScanStatus.COMPLETED, result.diagnostics_tail
    assert _results(result.raw_output) == [
        ("argus-m0-inert-canary", "/snapshot/app/hit.py", False)]
    assert result.coverage is not None
    assert result.coverage.scanned == ("app/control.py", "app/hit.py")
    assert result.coverage.unsupported_language == ("app/notes.md",)
    assert result.raw_output_sha256 == hashlib.sha256(result.raw_output).hexdigest()
    assert result.effective["cgroup:memory.max"] == str(1024 * 1024 * 1024)
    assert result.effective["cgroup:pids.max"] == "64"
    assert result.effective["cgroup:cpu.max"] == "100000 100000"
    assert result.effective["cgroup:memory.swap.max"] == "0"
    assert result.effective["SystemCallArchitectures"] == "native"
    assert result.memory_peak_bytes is not None
    assert 0 < result.memory_peak_bytes < 1024 * 1024 * 1024
    again = scan(sealed)
    assert again.execution_digest == result.execution_digest
    # Raw bytes include a profiling "time" block; the analysis content is deterministic.
    keep = ("results", "errors", "paths")
    assert {k: json.loads(again.raw_output)[k] for k in keep} == \
        {k: json.loads(result.raw_output)[k] for k in keep}
    assert scan(sealed, _scanner(per_file_timeout_seconds=10)).execution_digest \
        != result.execution_digest
    # The ingestion timeout is execution identity, not snapshot identity.
    stretched = scan(sealed, resolve_execution(IngestLimits(wall_seconds=7)))
    assert stretched.execution_digest != result.execution_digest
    assert stretched.status is ScanStatus.COMPLETED


@live
def test_parse_error_is_incomplete_coverage(control_unit: str, tmp_path: Path) -> None:
    result = scan(_sealed(tmp_path, SCAN_FIXTURES["semgrep parse error"]))
    assert result.status is ScanStatus.INCOMPLETE
    assert result.coverage is not None
    assert result.coverage.errors == (("app/bad.py", "PartialParsing"),)


@live
def test_repository_suppression_is_reported_not_dropped(control_unit: str,
                                                        tmp_path: Path) -> None:
    result = scan(_sealed(tmp_path, SCAN_FIXTURES["semgrep repository suppression"]))
    assert result.coverage is not None and result.coverage.repository_suppressed_results == 1
    assert ("argus-m0-inert-canary", "/snapshot/app/quiet.py", True) in \
        _results(result.raw_output)


@live
def test_real_scanner_timeout(control_unit: str, big: SealedSnapshot) -> None:
    result = scan(big, _scanner(runtime_seconds=1))
    assert result.status is ScanStatus.TIMEOUT and result.coverage is None


@live
@pytest.mark.oom
def test_real_scanner_memory_limit(control_unit: str, big: SealedSnapshot) -> None:
    result = scan(big, _scanner(memory_bytes=48 * 1024 * 1024, engine_memory_mib=32))
    assert result.status is ScanStatus.OOM


@live
def test_real_scanner_cancellation(control_unit: str, big: SealedSnapshot) -> None:
    cancel = threading.Event()
    threading.Timer(0.5, cancel.set).start()
    result = scan(big, cancel=cancel)
    assert result.status is ScanStatus.CANCELLED


@live
def test_real_scanner_output_limit(control_unit: str, tmp_path: Path) -> None:
    result = scan(_sealed(tmp_path, FIXTURE), _scanner(max_output_bytes=256))
    assert result.status is ScanStatus.OUTPUT_LIMIT and result.coverage is None


@live
def test_snapshot_unchanged_by_scan(control_unit: str, tmp_path: Path) -> None:
    sealed = _sealed(tmp_path, FIXTURE)
    before = {p: p.read_bytes() for p in sealed.files_root.rglob("*") if p.is_file()}
    scan(sealed)
    after = {p: p.read_bytes() for p in sealed.files_root.rglob("*") if p.is_file()}
    assert before == after


def _argus_scan_units() -> list[str]:
    done = subprocess.run(["systemctl", "--user", "list-units", "--all", "--plain", "--no-legend",
                           "argus-scan-*"], env=session_environment(), capture_output=True,
                          text=True, check=True)
    return [line.split()[0] for line in done.stdout.splitlines() if line.strip()]


@live
@pytest.mark.parametrize("race", ["content_rewritten", "directory_swapped"])
def test_change_between_verification_and_mount_is_refused(
    control_unit: str, tmp_path: Path, monkeypatch: pytest.MonkeyPatch, race: str
) -> None:
    """Simulate a writer acting after host verification but before the sandbox mounts."""
    sealed = _sealed(tmp_path, FIXTURE)
    real = run_bounded

    def racing(*args: object, **kwargs: object) -> object:
        if race == "content_rewritten":
            target = sealed.files_root / "app" / "control.py"
            target.chmod(0o644)
            target.write_text("def handler():\n    argus_scan_canary()\n")
            target.chmod(0o444)
        else:
            # Identical bytes in a different directory: every checksum still matches, so
            # only the mount-identity check can tell it is not the verified snapshot.
            scan_dir = sealed.files_root.parent
            scan_dir.rename(scan_dir.with_name(scan_dir.name + ".orig"))
            shutil.copytree(scan_dir.with_name(scan_dir.name + ".orig"), scan_dir)
        return real(*args, **kwargs)  # type: ignore[arg-type]

    monkeypatch.setattr(semgrep, "run_bounded", racing)
    with pytest.raises(ScanError, match="snapshot_invalid"):
        scan(sealed)
    assert _argus_scan_units() == []
