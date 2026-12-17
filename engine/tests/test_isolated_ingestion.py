"""Isolated ingestion through the qualified bounded runtime."""

import dataclasses
import errno
import hashlib
import io
import json
import os
import tempfile
import threading
import uuid
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest

from argus.execution import ResolvedExecution
from argus.runtime import sandbox
from argus.runtime.identity import resolve_identity
from argus.runtime.sandbox import (
    Bind,
    Outcome,
    RunResult,
    run_bounded,
    sandbox_available,
)
from argus.scanner.semgrep import resolve_execution
from argus.snapshot import (
    IngestLimits,
    SealedSnapshot,
    SnapshotError,
    SnapshotErrorCode,
    SnapshotRequest,
    SourcePolicy,
    seal_snapshot,
)
from argus.snapshot import isolated as isolated_module
from argus.snapshot import seal as seal_module
from argus.snapshot.isolated import (
    ingestion_spec,
    required_free_bytes,
    seal_snapshot_isolated,
)
from argus.snapshot.relay import RelayIndex, build_from_relay, emit_objects, stream_cap
from argus.snapshot.seal import verify_sealed
from tests.gitfixture import git, make_inert_repo
from tests.host_fixtures import symlink_rejection_commit
from tests.livegate import live_gate
from tests.test_snapshot import GOLDEN_CONTENT, GOLDEN_MANIFEST

REASON = sandbox_available()
live = live_gate(None if REASON is None else f"sandbox unavailable: {REASON}")
Code = SnapshotErrorCode


@pytest.fixture
def repo(tmp_path: Path) -> tuple[Path, str]:
    return make_inert_repo(tmp_path / "source")


@pytest.fixture
def out(tmp_path: Path) -> Path:
    root = tmp_path / "snapshots"
    root.mkdir(mode=0o700)
    return root


def req(commit: str) -> SnapshotRequest:
    return SnapshotRequest(str(uuid.uuid4()), "fixture", commit)


EXECUTION = resolve_execution()
IDENTITY = resolve_identity()


def isolated(policy: SourcePolicy, request: SnapshotRequest, root: Path,
             execution: ResolvedExecution = EXECUTION, **kwargs: object) -> SealedSnapshot:
    """Isolated ingestion with the trusted recorded configuration digest."""
    return seal_snapshot_isolated(policy, request, root, execution, execution.digest(),
                                  **kwargs)  # type: ignore[arg-type]


PROBE = Path(__file__).with_name("sandbox_probe.py")
MiB = 1024 * 1024


def _staging(out: Path, scan_id: str) -> Path:
    return Path(tempfile.mkdtemp(prefix=f".staging-{scan_id}-", dir=out))


def test_ingestion_spec_uses_approved_limits(repo: tuple[Path, str], out: Path) -> None:
    request = req(repo[1])
    spool = out / "spool-test"
    spec = ingestion_spec(repo[0], spool, request, IngestLimits(), IDENTITY)
    limits = spec.limits
    assert (limits.memory_bytes, limits.tasks, limits.cpu_percent) == (256 * 1024 * 1024, 32, 100)
    assert limits.runtime_seconds == 60 + 5
    assert limits.scratch_bytes == 16 * 1024 * 1024
    assert [bind for bind in spec.binds if bind.writable] == []  # no writable host path
    assert all(bind.source != out for bind in spec.binds)
    assert spec.stdout_file == spool
    assert limits.max_stdout_bytes == stream_cap(IngestLimits())
    assert stream_cap(IngestLimits()) == 512 * MiB + 32 * MiB + (100_000 + 2) * 128 + 4096
    assert required_free_bytes(IngestLimits()) == stream_cap(IngestLimits()) + 528 * MiB
    assert "out" not in json.loads(spec.stdin)


def test_insufficient_disk_fails_before_anything_runs(repo: tuple[Path, str], out: Path,
                                                      monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(isolated_module, "free_bytes", lambda _path: 1024)
    with pytest.raises(SnapshotError) as exc:
        isolated(SourcePolicy({"fixture": repo[0]}), req(repo[1]), out)
    assert exc.value.code is Code.OUTPUT_FAILURE and "free space" in exc.value.detail
    assert os.listdir(out) == []


def test_ingestion_refuses_untrusted_execution_configuration(repo: tuple[Path, str],
                                                             out: Path) -> None:
    pol = SourcePolicy({"fixture": repo[0]})
    recorded = EXECUTION.digest()
    stretched = ResolvedExecution(
        {**EXECUTION.ingestion, "limits": {**EXECUTION.ingestion["limits"], "wall_seconds": 600}},
        EXECUTION.scanner, EXECUTION.identity)
    loosened = ResolvedExecution(
        {**EXECUTION.ingestion,
         "runtime": {**EXECUTION.ingestion["runtime"], "memory_bytes": 8 * 1024 ** 3}},
        EXECUTION.scanner, EXECUTION.identity)
    cases = [(stretched, recorded), (loosened, loosened.digest())]
    for execution, digest in cases:
        with pytest.raises(SnapshotError) as exc:
            seal_snapshot_isolated(pol, req(repo[1]), out, execution, digest)
        assert exc.value.code is Code.EXECUTION_CONFIG_INVALID
    assert os.listdir(out) == []


def test_unavailable_sandbox_fails_closed(repo: tuple[Path, str], out: Path,
                                          monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(sandbox, "sandbox_available", lambda: "forced for test")
    with pytest.raises(SnapshotError) as exc:
        isolated(SourcePolicy({"fixture": repo[0]}), req(repo[1]), out)
    assert exc.value.code is Code.SANDBOX_UNAVAILABLE
    assert os.listdir(out) == []


@live
def test_isolated_matches_in_process_and_golden(repo: tuple[Path, str], out: Path) -> None:
    runs: list[RunResult] = []
    isolated_snapshot = isolated(SourcePolicy({"fixture": repo[0]}), req(repo[1]), out,
                                 on_run=runs.append)
    in_process = seal_snapshot(SourcePolicy({"fixture": repo[0]}), req(repo[1]), out)
    assert isolated_snapshot.content_digest == in_process.content_digest == GOLDEN_CONTENT
    assert isolated_snapshot.manifest_digest == in_process.manifest_digest == GOLDEN_MANIFEST
    run = runs[0]
    assert run.outcome is Outcome.COMPLETED and run.cleanup.proven and run.cleanup.identified
    assert not isolated_snapshot.reused
    assert run.effective["cgroup:memory.max"] == str(256 * 1024 * 1024)
    assert run.effective["cgroup:memory.swap.max"] == "0"
    assert run.effective["cgroup:pids.max"] == "32"
    assert run.effective["cgroup:cpu.max"] == "100000 100000"
    assert run.effective["RuntimeMaxUSec"] == "1min 5s"
    assert run.effective["SystemCallArchitectures"] == "native"
    assert run.memory_peak_bytes is not None and run.memory_peak_bytes < 256 * 1024 * 1024


@live
def test_isolated_retry_and_digest_binding(repo: tuple[Path, str], out: Path) -> None:
    pol = SourcePolicy({"fixture": repo[0]})
    request = req(repo[1])
    first = isolated(pol, request, out)
    with pytest.raises(SnapshotError) as exc:
        isolated(pol, request, out)
    assert exc.value.code is Code.SNAPSHOT_CONFLICT
    again = isolated(pol, request, out,
                                   expected_manifest_digest=first.manifest_digest)
    assert again.reused and again.manifest_digest == first.manifest_digest


@live
def test_isolated_hooks_never_execute(repo: tuple[Path, str], out: Path) -> None:
    path, commit = repo
    canary = path.parent / "CANARY"
    hook = path / ".git/hooks/post-checkout"
    hook.write_text(f"#!/bin/sh\ntouch {canary}\n")
    hook.chmod(0o755)
    git(path, "config", "core.fsmonitor", f"touch {canary}")
    isolated(SourcePolicy({"fixture": path}), req(commit), out)
    assert not canary.exists()


@live
def test_isolated_rejection_is_reported_without_output(repo: tuple[Path, str], out: Path) -> None:
    path = repo[0]
    bad = symlink_rejection_commit(path)
    with pytest.raises(SnapshotError) as exc:
        isolated(SourcePolicy({"fixture": path}), req(bad), out)
    assert exc.value.code is Code.UNSAFE_ENTRY
    assert os.listdir(out) == []


@live
def test_isolated_cancellation_leaves_nothing(repo: tuple[Path, str], out: Path) -> None:
    cancel = threading.Event()
    cancel.set()
    runs: list[RunResult] = []
    with pytest.raises(SnapshotError) as exc:
        isolated(SourcePolicy({"fixture": repo[0]}), req(repo[1]), out,
                               cancel=cancel, on_run=runs.append)
    assert exc.value.code is Code.CANCELLED
    assert runs[0].cleanup.proven
    assert os.listdir(out) == []


@live
def test_isolated_source_is_read_only(repo: tuple[Path, str], out: Path) -> None:
    before = sorted(p.name for p in (repo[0] / ".git").iterdir())
    isolated(SourcePolicy({"fixture": repo[0]}), req(repo[1]), out)
    assert sorted(p.name for p in (repo[0] / ".git").iterdir()) == before


# ------------------------------------------------------------ filesystem isolation of the worker


def _probe_spec(repo: Path, spool: Path, request: SnapshotRequest, mode: str, *args: str,
                env: dict[str, str] | None = None) -> object:
    """The real ingestion spec with only the program swapped for the inert probe."""
    spec = ingestion_spec(repo, spool, request, IngestLimits(), IDENTITY)
    return dataclasses.replace(
        spec,
        argv=(spec.argv[0], "-I", "-S", "/probe/probe.py", mode, *args),
        binds=(*spec.binds, Bind(PROBE, "/probe/probe.py")),
        env=env or {},
    )


@live
def test_worker_cannot_reach_other_snapshots_or_staging(repo: tuple[Path, str], out: Path) -> None:
    pol = SourcePolicy({"fixture": repo[0]})
    sibling = seal_snapshot(pol, req(repo[1]), out)
    sibling_staging = _staging(out, str(uuid.uuid4()))
    (sibling_staging / "partial").write_bytes(b"other attempt")
    request = req(repo[1])
    paths = {
        "snapshots_root": str(out),
        "sibling_dir": str(out / sibling.scan_id),
        "sibling_manifest": str(out / sibling.scan_id / "manifest.json"),
        "sibling_staging": str(sibling_staging),
        "source": str(repo[0]),
        "source_file": str(repo[0] / "README.md"),
    }
    spec = _probe_spec(repo[0], out / "spool-probe", request, "escape",
                       env={"ARGUS_PROBE_PATHS": json.dumps(paths)})
    result = run_bounded(spec)  # type: ignore[arg-type]
    assert result.outcome is Outcome.COMPLETED and result.cleanup.proven, result.stderr_tail
    report = json.loads((out / "spool-probe").read_bytes())  # stdout is spooled to a file
    assert report == {
        "list_snapshots_root": "ENOENT",
        "read_sibling_manifest": "ENOENT",
        "write_sibling_snapshot": "ENOENT",
        "write_sibling_staging": "ENOENT",
        "write_source": "EROFS",
        "write_root": "EROFS",
        "write_out_parent": "ENOENT",
        "hardlink_source_into_out": "ENOENT",  # no /out: nothing on the host is writable
        "write_out": "ENOENT",
        "write_scratch": "ok",
    }
    assert (sibling_staging / "partial").read_bytes() == b"other attempt"
    assert sorted(os.listdir(sibling_staging)) == ["partial"]
    again = verify_sealed(pol, SnapshotRequest(sibling.scan_id, "fixture", repo[1]), out,
                          IngestLimits(), expected_manifest_digest=sibling.manifest_digest)
    assert again.content_digest == sibling.content_digest


# ------------------------------------------------------------ relay verification (CI-safe)


def _relay(repo: Path, commit: str, limits: IngestLimits | None = None) -> bytes:
    buffer = io.BytesIO()
    emit_objects(SourcePolicy({"fixture": repo}), SnapshotRequest(str(uuid.uuid4()), "fixture",
                                                                  commit),
                 limits or IngestLimits(), buffer)
    return buffer.getvalue()


def _frames(stream: bytes) -> tuple[bytes, list[tuple[bytes, bytes, bytes]], bytes]:
    """Split a relay stream into (header line, [(type, oid, body)], trailer)."""
    view = io.BytesIO(stream)
    header = view.readline()
    frames: list[tuple[bytes, bytes, bytes]] = []
    while True:
        line = view.readline()
        parts = line.rstrip(b"\n").split(b" ")
        if len(parts) != 3:
            return header, frames, line + view.read()
        body = view.read(int(parts[2]))
        assert view.read(1) == b"\n"
        frames.append((parts[0], parts[1], body))


def _join(header: bytes, frames: list[tuple[bytes, bytes, bytes]], trailer: bytes) -> bytes:
    return header + b"".join(b"%s %s %d\n%s\n" % (t, o, len(b), b) for t, o, b in frames) \
        + trailer


def _oid(kind: bytes, body: bytes) -> bytes:
    return hashlib.sha1(b"%s %d\0" % (kind, len(body)) + body).hexdigest().encode()


def _build(stream: bytes, out: Path, commit: str,
           limits: IngestLimits | None = None) -> tuple[dict[str, Any], str]:
    spool = out / f"spool-{uuid.uuid4()}"
    spool.write_bytes(stream)
    request = SnapshotRequest(str(uuid.uuid4()), "fixture", commit)
    return build_from_relay(spool, str(_staging(out, request.scan_id)), request,
                            limits or IngestLimits())


def _code(action: object) -> SnapshotErrorCode:
    with pytest.raises(SnapshotError) as exc:
        action()  # type: ignore[operator]
    return exc.value.code


def test_parent_rebuild_from_honest_relay_matches_golden(repo: tuple[Path, str],
                                                          out: Path) -> None:
    body, digest = _build(_relay(*repo), out, repo[1])
    assert digest == GOLDEN_MANIFEST and body["content_digest"] == GOLDEN_CONTENT
    reasons = {item["path"]: item["reason"] for item in body["exclusions"]}
    assert reasons == {"data/blob.bin": "binary", "data/latin1.txt": "unsupported_encoding"}


def _blob_frame(frames: list[tuple[bytes, bytes, bytes]], content: bytes) -> int:
    return next(i for i, (t, _o, b) in enumerate(frames) if t == b"blob" and b == content)


@pytest.mark.parametrize("attack", [
    "omit_blob", "alter_blob_keep_id", "substitute_blob_with_its_own_id",
    "drop_tree_entry_and_rehash_tree", "forge_commit", "extra_object", "duplicate_object",
    "truncated", "data_after_end", "binary_presented_as_text",
])
def test_compromised_worker_cannot_omit_modify_or_misclassify(repo: tuple[Path, str], out: Path,
                                                              attack: str) -> None:
    header, frames, trailer = _frames(_relay(*repo))
    readme = _blob_frame(frames, b"# Inert fixture\n")
    if attack == "omit_blob":
        del frames[readme]
    elif attack == "alter_blob_keep_id":
        t, o, _b = frames[readme]
        frames[readme] = (t, o, b"# Altered fixture\n")
    elif attack == "substitute_blob_with_its_own_id":
        replacement = b"# Altered fixture\n"
        frames[readme] = (b"blob", _oid(b"blob", replacement), replacement)
    elif attack == "drop_tree_entry_and_rehash_tree":
        index = next(i for i, (t, _o, b) in enumerate(frames) if t == b"tree" and b"README.md" in b)
        t, o, body = frames[index]
        start = body.index(b"100644 README.md\0")
        trimmed = body[:start] + body[start + len(b"100644 README.md\0") + 20:]
        frames[index] = (t, _oid(b"tree", trimmed), trimmed)
        del frames[readme]
    elif attack == "forge_commit":
        t, o, body = frames[0]
        forged = body.replace(b"inert fixture", b"forged fixture")
        frames[0] = (t, _oid(b"commit", forged), forged)
    elif attack == "extra_object":
        planted = b"planted = True\n"
        frames.append((b"blob", _oid(b"blob", planted), planted))
    elif attack == "duplicate_object":
        frames.append(frames[readme])
    elif attack == "truncated":
        trailer = b""
    elif attack == "data_after_end":
        trailer += b"blob"
    else:
        # The worker sends no labels at all: classification is the parent's, from verified bytes.
        built, _digest = _build(_join(header, frames, trailer), out, repo[1])
        assert {i["path"] for i in built["files"]} >= {"README.md"}
        assert "data/blob.bin" not in {i["path"] for i in built["files"]}
        return
    code = _code(lambda: _build(_join(header, frames, trailer), out, repo[1]))
    assert code is Code.SNAPSHOT_CORRUPT


def test_relayed_symlink_is_rejected_by_the_parent(repo: tuple[Path, str], out: Path) -> None:
    path = repo[0]
    bad = symlink_rejection_commit(path)
    assert _code(lambda: _build(_relay(path, bad), out, bad)) is Code.UNSAFE_ENTRY


def test_relay_bounds_are_enforced_by_the_parent(repo: tuple[Path, str], out: Path) -> None:
    stream = _relay(*repo)
    small = IngestLimits(max_total_bytes=16)
    assert _code(lambda: _build(stream, out, repo[1], small)) is Code.LIMIT_EXCEEDED


def test_worker_error_frame_is_only_a_failure(repo: tuple[Path, str], out: Path) -> None:
    header = b"argus-objects/1 sha1\n"
    for code, expected in (("unsafe_entry", Code.UNSAFE_ENTRY),
                           ("no_such_code", Code.ISOLATION_FAILURE)):
        body = json.dumps({"code": code, "detail": "claimed"}).encode()
        stream = header + b"error %d\n%s\n" % (len(body), body)
        assert _code(lambda s=stream: _build(s, out, repo[1])) is expected


@live
def test_relay_stream_cap_stops_the_worker(repo: tuple[Path, str], out: Path,
                                           monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(isolated_module, "stream_cap", lambda _limits: 64)
    runs: list[RunResult] = []
    assert _code(lambda: isolated(SourcePolicy({"fixture": repo[0]}), req(repo[1]), out,
                                  on_run=runs.append)) is Code.LIMIT_EXCEEDED
    assert runs[0].outcome is Outcome.OUTPUT_LIMIT and runs[0].cleanup.proven
    assert os.listdir(out) == []


def _verdict(action: object) -> str:
    try:
        result = action()  # type: ignore[operator]
    except SnapshotError as exc:
        return exc.code.value
    return str(result)


@pytest.mark.parametrize("limits", [
    IngestLimits(),
    IngestLimits(max_text_file_bytes=4),
    IngestLimits(max_total_bytes=16),
    IngestLimits(max_entries=3),
    IngestLimits(max_depth=1),
    IngestLimits(max_path_bytes=8),
    IngestLimits(max_manifest_bytes=64),
    IngestLimits(max_manifest_bytes=1500),
], ids=["default", "text_file", "total", "entries", "depth", "path", "trees", "manifest"])
def test_relay_and_in_process_export_reach_the_same_verdict(repo: tuple[Path, str], out: Path,
                                                            limits: IngestLimits) -> None:
    """Both paths apply identical admission rules and bounds (the relay adds no rule)."""
    path, commit = repo
    request = req(commit)
    in_process = _verdict(lambda: seal_snapshot(SourcePolicy({"fixture": path}), request, out,
                                                limits).manifest_digest)

    def relayed() -> str:
        return _build(_relay(path, commit, limits), out, commit, limits)[1]
    assert _verdict(relayed) == in_process


def test_relay_round_trips_a_sha256_repository(tmp_path: Path, out: Path) -> None:
    path, commit = make_inert_repo(tmp_path / "sha256", "sha256")
    request = req(commit)
    expected = seal_snapshot(SourcePolicy({"fixture": path}), request, out).manifest_digest
    assert _build(_relay(path, commit), out, commit)[1] == expected
    header, frames, trailer = _frames(_relay(path, commit))
    assert header == b"argus-objects/1 sha256\n"
    t, o, body = frames[-1]
    frames[-1] = (t, o, body + b"!")
    assert _code(lambda: _build(_join(header, frames, trailer), out, commit)) \
        is Code.SNAPSHOT_CORRUPT


def test_disk_failure_while_building_leaves_nothing(repo: tuple[Path, str], out: Path,
                                                    monkeypatch: pytest.MonkeyPatch) -> None:
    """ENOSPC (or any write error) while the parent writes the snapshot fails closed."""
    spool = out / "spool-enospc"
    spool.write_bytes(_relay(*repo))
    monkeypatch.setattr(seal_module, "_write_file", _raise_enospc)
    monkeypatch.setattr(isolated_module, "run_bounded", _fake_run(spool))
    with pytest.raises(SnapshotError) as exc:
        isolated(SourcePolicy({"fixture": repo[0]}), req(repo[1]), out)
    assert exc.value.code is Code.OUTPUT_FAILURE
    assert os.listdir(out) == ["spool-enospc"]


def _raise_enospc(*_args: object) -> None:
    raise OSError(errno.ENOSPC, os.strerror(errno.ENOSPC))


def _fake_run(stream: Path) -> object:
    """Stand-in for the sandbox: delivers a recorded relay stream to the spec's spool."""
    def run(spec: object, _cancel: object = None) -> object:
        target = spec.stdout_file  # type: ignore[attr-defined]
        target.write_bytes(stream.read_bytes())
        proof = SimpleNamespace(proven=True)
        return SimpleNamespace(outcome=Outcome.COMPLETED, cleanup=proof)
    return run


@pytest.mark.parametrize("kind", ["blob", "tree"])
def test_spool_rewritten_after_indexing_is_refused(repo: tuple[Path, str], out: Path,
                                                   kind: str) -> None:
    """A same-offset, same-length rewrite between hashing and use is detected at use."""
    path, commit = repo
    spool = out / "spool-race"
    spool.write_bytes(_relay(path, commit))
    index = RelayIndex(spool, IngestLimits())
    oid, found = next((o, f) for o, f in index.objects.items()
                      if f.object_type == kind and f.size > 4)
    with open(spool, "r+b") as handle:
        handle.seek(found.offset)
        original = handle.read(found.size)
        handle.seek(found.offset)
        handle.write(bytes(b ^ 0x01 for b in original[:4]) + original[4:])
    with pytest.raises(SnapshotError) as exc:
        index.read(oid, kind, 1 << 30)
    assert exc.value.code is Code.SNAPSHOT_CORRUPT


def test_build_refuses_spool_rewritten_during_build(repo: tuple[Path, str], out: Path,
                                                    monkeypatch: pytest.MonkeyPatch) -> None:
    """End to end: the README blob is altered after the index was verified."""
    path, commit = repo
    spool = out / "spool-race-build"
    spool.write_bytes(_relay(path, commit))
    real_scan = RelayIndex._scan

    def scan_then_tamper(self: RelayIndex, handle: object, limits: IngestLimits) -> None:
        real_scan(self, handle, limits)  # type: ignore[arg-type]
        data = spool.read_bytes()
        spool.write_bytes(data.replace(b"# Inert fixture\n", b"# Inert fixturE\n"))
    monkeypatch.setattr(RelayIndex, "_scan", scan_then_tamper)
    request = SnapshotRequest(str(uuid.uuid4()), "fixture", commit)
    with pytest.raises(SnapshotError) as exc:
        build_from_relay(spool, str(_staging(out, request.scan_id)), request, IngestLimits())
    assert exc.value.code is Code.SNAPSHOT_CORRUPT
