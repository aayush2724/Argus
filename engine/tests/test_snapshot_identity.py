"""Owner identity decisions (2026-12-16) and ingestion hardening."""

import fcntl
import json
import os
import uuid
from collections.abc import Callable
from pathlib import Path

import pytest

from argus.snapshot import (
    IngestLimits,
    SealedSnapshot,
    SnapshotError,
    SnapshotErrorCode,
    SnapshotRequest,
    SourcePolicy,
    cleanup_abandoned_staging,
    git_source,
    load_sealed_snapshot,
    seal_snapshot,
)
from argus.snapshot.git_source import parse_git_version
from argus.snapshot.seal import canonical_json
from tests.gitfixture import git, make_inert_repo

Code = SnapshotErrorCode


@pytest.fixture
def repo(tmp_path: Path) -> tuple[Path, str]:
    return make_inert_repo(tmp_path / "source")


@pytest.fixture
def out(tmp_path: Path) -> Path:
    root = tmp_path / "snapshots"
    root.mkdir(mode=0o700)
    return root


def seal(path: Path, commit: str, out: Path, source_id: str = "fixture",
         limits: IngestLimits | None = None, scan_id: str | None = None) -> SealedSnapshot:
    req = SnapshotRequest(scan_id or str(uuid.uuid4()), source_id, commit)
    return seal_snapshot(SourcePolicy({source_id: path}), req, out, limits)


def code_of(call: Callable[[], object]) -> SnapshotErrorCode:
    with pytest.raises(SnapshotError) as exc:
        call()
    return exc.value.code


# ------------------------------------------------------------ identity decisions


def test_object_format_changes_manifest_not_content(tmp_path: Path, out: Path) -> None:
    sha1_path, sha1_commit = make_inert_repo(tmp_path / "sha1")
    sha256_path, sha256_commit = make_inert_repo(tmp_path / "sha256", object_format="sha256")
    a = seal(sha1_path, sha1_commit, out)
    b = seal(sha256_path, sha256_commit, out)
    assert a.content_digest == b.content_digest
    assert a.manifest_digest != b.manifest_digest


def test_source_id_is_provenance_only(repo: tuple[Path, str], out: Path) -> None:
    a = seal(repo[0], repo[1], out, source_id="fixture")
    b = seal(repo[0], repo[1], out, source_id="mirror")
    assert a.manifest["source_id"] == "fixture" and b.manifest["source_id"] == "mirror"
    assert a.content_digest == b.content_digest
    assert a.manifest_digest != b.manifest_digest


def test_wall_seconds_is_execution_configuration(repo: tuple[Path, str], out: Path) -> None:
    a = seal(repo[0], repo[1], out, limits=IngestLimits(wall_seconds=60))
    b = seal(repo[0], repo[1], out, limits=IngestLimits(wall_seconds=7))
    assert (a.content_digest, a.manifest_digest) == (b.content_digest, b.manifest_digest)
    assert "wall_seconds" not in a.manifest["content_limits"]
    # Nothing execution-related is stored with the snapshot: consumers take it from the
    # trusted resolved configuration (tests/test_semgrep.py binds it to its digest).
    document = json.loads((out / a.scan_id / "manifest.json").read_bytes())
    assert set(document) == {"scan_id", "manifest_digest", "manifest"}
    # A retry under a different timeout still reuses the sealed snapshot.
    req = SnapshotRequest(a.scan_id, "fixture", repo[1])
    reused = load_sealed_snapshot(SourcePolicy({"fixture": repo[0]}), req, out,
                                  a.manifest_digest, IngestLimits(wall_seconds=5))
    assert reused.manifest_digest == a.manifest_digest


def test_execution_block_injected_into_manifest_is_corrupt(repo: tuple[Path, str],
                                                           out: Path) -> None:
    sealed = seal(repo[0], repo[1], out)
    path = out / sealed.scan_id / "manifest.json"
    document = json.loads(path.read_bytes())
    document["execution"] = {"wall_seconds": 9999}
    (out / sealed.scan_id).chmod(0o755)
    path.chmod(0o644)
    path.write_bytes(canonical_json(document))
    path.chmod(0o444)
    (out / sealed.scan_id).chmod(0o555)
    req = SnapshotRequest(sealed.scan_id, "fixture", repo[1])
    assert code_of(lambda: load_sealed_snapshot(SourcePolicy({"fixture": repo[0]}), req, out,
                                                sealed.manifest_digest)) is Code.SNAPSHOT_CORRUPT


def test_content_shaping_limits(repo: tuple[Path, str], out: Path) -> None:
    base = seal(repo[0], repo[1], out)
    shaped = seal(repo[0], repo[1], out, limits=IngestLimits(max_text_file_bytes=20))
    unchanged = seal(repo[0], repo[1], out, limits=IngestLimits(max_entries=50_000))
    assert shaped.content_digest != base.content_digest  # exclusions changed
    assert unchanged.content_digest == base.content_digest
    assert unchanged.manifest_digest != base.manifest_digest  # recorded limit changed


def test_approved_path_bounds_are_defaults() -> None:
    limits = IngestLimits()
    assert (limits.max_path_bytes, limits.max_depth) == (1024, 64)


def test_path_at_exact_bounds_is_admitted(tmp_path: Path, out: Path) -> None:
    path = tmp_path / "deep"
    path.mkdir()
    git(path, "init", "-q", "-b", "main")
    # 64 components and exactly 1,024 UTF-8 bytes.
    parts = ["d" * 15] * 63 + ["f" * 16]
    rel = "/".join(parts)
    assert len(rel.encode()) == 1024 and len(parts) == 64
    target = path / rel
    target.parent.mkdir(parents=True)
    target.write_bytes(b"x\n")
    git(path, "add", "-A")
    git(path, "commit", "-qm", "bounds")
    sealed = seal(path, git(path, "rev-parse", "HEAD"), out)
    assert [f["path"] for f in sealed.manifest["files"]] == [rel]
    over = SnapshotRequest(str(uuid.uuid4()), "fixture", git(path, "rev-parse", "HEAD"))
    for limits in (IngestLimits(max_path_bytes=1023), IngestLimits(max_depth=63)):
        assert code_of(lambda bound=limits: seal_snapshot(  # type: ignore[misc]
            SourcePolicy({"fixture": path}), over, out, bound)) is Code.LIMIT_EXCEEDED


def test_reentry_requires_recorded_digest(repo: tuple[Path, str], out: Path) -> None:
    first = seal(repo[0], repo[1], out)
    req = SnapshotRequest(first.scan_id, "fixture", repo[1])
    pol = SourcePolicy({"fixture": repo[0]})
    assert code_of(lambda: seal_snapshot(pol, req, out)) is Code.SNAPSHOT_CONFLICT
    wrong = "sha256:" + "1" * 64
    assert code_of(lambda: seal_snapshot(pol, req, out, expected_manifest_digest=wrong)) \
        is Code.SNAPSHOT_CORRUPT
    assert seal_snapshot(pol, req, out, expected_manifest_digest=first.manifest_digest).reused


# ------------------------------------------------------------ object store and Git


def _packed(repo: tuple[Path, str]) -> Path:
    git(repo[0], "gc", "-q")
    pack = repo[0] / ".git/objects/pack"
    assert any(p.suffix == ".pack" for p in pack.iterdir())
    return pack


@pytest.mark.parametrize("plant", ["pack_symlink", "loose_dir_symlink", "fifo", "promisor"])
def test_unsafe_object_store_entries(repo: tuple[Path, str], out: Path, plant: str,
                                     tmp_path: Path) -> None:
    objects = repo[0] / ".git/objects"
    if plant == "pack_symlink":
        (_packed(repo) / "pack-extra.pack").symlink_to("/etc/hostname")
    elif plant == "loose_dir_symlink":
        outside = tmp_path / "outside"
        outside.mkdir()
        (objects / "ff").symlink_to(outside)
    elif plant == "fifo":
        os.mkfifo(objects / "info" / "pipe")
    else:
        pack = _packed(repo)
        name = next(p for p in pack.iterdir() if p.suffix == ".pack").with_suffix(".promisor")
        name.write_bytes(b"")
    assert code_of(lambda: seal(repo[0], repo[1], out)) is Code.UNSUPPORTED_SOURCE
    assert os.listdir(out) == []


@pytest.mark.parametrize("entry", ["config", "HEAD", "packed-refs"])
def test_symlinked_control_files_rejected(repo: tuple[Path, str], out: Path, entry: str,
                                          tmp_path: Path) -> None:
    git_dir = repo[0] / ".git"
    git(repo[0], "pack-refs", "--all")
    outside = tmp_path / f"outside-{entry}"
    outside.write_bytes((git_dir / entry).read_bytes())
    (git_dir / entry).unlink()
    (git_dir / entry).symlink_to(outside)
    assert code_of(lambda: seal(repo[0], repo[1], out)) is Code.UNSUPPORTED_SOURCE


def test_partial_clone_config_rejected(repo: tuple[Path, str], out: Path) -> None:
    git(repo[0], "config", "remote.origin.promisor", "true")
    assert code_of(lambda: seal(repo[0], repo[1], out)) is Code.UNSUPPORTED_SOURCE


def test_grafts_rejected(repo: tuple[Path, str], out: Path) -> None:
    (repo[0] / ".git/info").mkdir(exist_ok=True)
    (repo[0] / ".git/info/grafts").write_text(repo[1] + "\n")
    assert code_of(lambda: seal(repo[0], repo[1], out)) is Code.UNSUPPORTED_SOURCE


def test_git_version_floor(repo: tuple[Path, str], out: Path,
                           monkeypatch: pytest.MonkeyPatch) -> None:
    assert parse_git_version("git version 2.56.1") == (2, 56, 1)
    assert parse_git_version("git version 2.44.0.windows.1") == (2, 44, 0)
    for bad in ("git version two", "hg 6.0", ""):
        with pytest.raises(SnapshotError):
            parse_git_version(bad)
    monkeypatch.setattr(git_source, "MIN_GIT_VERSION", (99, 0, 0))
    assert code_of(lambda: seal(repo[0], repo[1], out)) is Code.GIT_UNSUPPORTED
    assert os.listdir(out) == []


# ------------------------------------------------------------ staging cleanup


def _staging(out: Path, scan_id: str, suffix: str = "abcd1234") -> Path:
    path = out / f".staging-{scan_id}-{suffix}"
    path.mkdir(mode=0o700)
    (path / "files").mkdir()
    (path / "files" / "partial.py").write_bytes(b"x")
    (path / "files").chmod(0o555)
    return path


def test_cleanup_is_scoped(repo: tuple[Path, str], out: Path, tmp_path: Path) -> None:
    published = seal(repo[0], repo[1], out)
    abandoned_id, other_id, live_id = (str(uuid.uuid4()) for _ in range(3))
    abandoned = _staging(out, abandoned_id)
    other = _staging(out, other_id)
    live = _staging(out, live_id)
    decoy = tmp_path / "decoy"
    decoy.mkdir()
    (decoy / "keep").write_bytes(b"k")
    link = out / f".staging-{uuid.uuid4()!s}-linkxxxx"
    link.symlink_to(decoy)
    unrelated = out / "operator-notes"
    unrelated.mkdir()
    lookalike = out / f".staging-{abandoned_id}"  # no random suffix
    lookalike.mkdir()

    live_fd = os.open(live, os.O_RDONLY | os.O_DIRECTORY)
    fcntl.flock(live_fd, fcntl.LOCK_SH)  # any holder (parent or worker) keeps staging
    try:
        assert cleanup_abandoned_staging(out, scan_id=abandoned_id) == [abandoned.name]
        assert other.exists()
        removed = cleanup_abandoned_staging(out)
        assert removed == [other.name]
    finally:
        os.close(live_fd)
    assert live.exists() and link.is_symlink() and (decoy / "keep").exists()
    assert unrelated.exists() and lookalike.exists()
    assert (out / published.scan_id / "manifest.json").exists()
    assert cleanup_abandoned_staging(out) == [live.name]  # lock released: now abandoned


def test_failed_export_releases_and_removes_staging(repo: tuple[Path, str], out: Path) -> None:
    assert code_of(lambda: seal(repo[0], repo[1], out, limits=IngestLimits(max_entries=2))) \
        is Code.LIMIT_EXCEEDED
    assert os.listdir(out) == []
    assert cleanup_abandoned_staging(out) == []
