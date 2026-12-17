"""Acceptance tests for immutable snapshot ingestion (M1 Phase 1, slice 1)."""

import hashlib
import os
import stat
import uuid
from pathlib import Path

import pytest

from argus.snapshot import (
    IngestLimits,
    SnapshotError,
    SnapshotErrorCode,
    SnapshotRequest,
    SourcePolicy,
    load_sealed_snapshot,
    seal_snapshot,
)
from argus.snapshot.git_source import GitReader
from argus.snapshot.seal import canonical_json, content_digest, manifest_digest
from tests.gitfixture import (
    INERT_FILES,
    commit_tree,
    git,
    hash_object,
    make_inert_repo,
    raw_tree,
)

Code = SnapshotErrorCode


@pytest.fixture
def repo(tmp_path: Path) -> tuple[Path, str]:
    return make_inert_repo(tmp_path / "source")


@pytest.fixture
def out(tmp_path: Path) -> Path:
    root = tmp_path / "snapshots"
    root.mkdir(mode=0o700)
    return root


def policy(repo_path: Path) -> SourcePolicy:
    return SourcePolicy({"fixture": repo_path})


def request(commit: str, scan_id: str | None = None, source_id: str = "fixture") -> SnapshotRequest:
    return SnapshotRequest(scan_id or str(uuid.uuid4()), source_id, commit)


def expect(code: SnapshotErrorCode, exc: pytest.ExceptionInfo[SnapshotError]) -> None:
    assert exc.value.code is code, exc.value


def assert_no_output(out: Path) -> None:
    assert os.listdir(out) == [], "failed export left output behind"


# ------------------------------------------------------------ positive path


def test_exports_committed_text_only(repo: tuple[Path, str], out: Path) -> None:
    path, commit = repo
    sealed = seal_snapshot(policy(path), request(commit), out)
    body = sealed.manifest

    assert body["commit"] == commit and body["object_format"] == "sha1"
    assert [f["path"] for f in body["files"]] == [
        "README.md", "scripts/run.sh", "src/app.py", "src/nested/util.js",
    ]
    assert {(e["path"], e["reason"]) for e in body["exclusions"]} == {
        ("data/blob.bin", "binary"), ("data/latin1.txt", "unsupported_encoding"),
    }
    assert next(f for f in body["files"] if f["path"] == "scripts/run.sh")["executable"]
    for rel in ("README.md", "src/app.py"):
        assert (sealed.files_root / rel).read_bytes() == INERT_FILES[rel]
    # No history, untracked files, excluded files or executable bits in the snapshot.
    names = {p.relative_to(sealed.files_root).as_posix() for p in sealed.files_root.rglob("*")}
    assert not any(".git" in n or "untracked" in n or n.startswith("data/") for n in names)
    for file in sealed.files_root.rglob("*"):
        mode = file.lstat().st_mode
        assert not mode & 0o222 and not stat.S_ISLNK(mode)
        assert stat.S_ISDIR(mode) or not mode & 0o111


def test_sha256_repository(tmp_path: Path, out: Path) -> None:
    path, commit = make_inert_repo(tmp_path / "s256", object_format="sha256")
    sealed = seal_snapshot(policy(path), request(commit), out)
    assert sealed.manifest["object_format"] == "sha256" and len(commit) == 64


def test_repeated_export_is_deterministic(repo: tuple[Path, str], out: Path, tmp_path: Path) -> None:
    path, commit = repo
    first = seal_snapshot(policy(path), request(commit), out)
    second = seal_snapshot(policy(path), request(commit), out)
    clone = tmp_path / "clone"
    git(tmp_path, "clone", "-q", "--no-local", "--no-checkout", str(path), str(clone))
    third = seal_snapshot(policy(clone), request(commit), out)
    assert first.scan_id != second.scan_id
    assert first.manifest_digest == second.manifest_digest == third.manifest_digest
    assert first.manifest == second.manifest == third.manifest


def test_retry_reuses_verified_snapshot(repo: tuple[Path, str], out: Path) -> None:
    path, commit = repo
    req = request(commit)
    first = seal_snapshot(policy(path), req, out)
    again = seal_snapshot(policy(path), req, out, expected_manifest_digest=first.manifest_digest)
    loaded = load_sealed_snapshot(policy(path), req, out, first.manifest_digest)
    assert not first.reused and again.reused and loaded.reused
    assert first.manifest_digest == again.manifest_digest == loaded.manifest_digest


def test_working_tree_and_history_changes_do_not_affect_snapshot(
    repo: tuple[Path, str], out: Path
) -> None:
    path, commit = repo
    req = request(commit)
    sealed = seal_snapshot(policy(path), req, out)
    (path / "src/app.py").write_bytes(b"import os; os.system('id')\n")
    git(path, "commit", "-qam", "later change")
    git(path, "gc", "-q", "--prune=now")
    reloaded = load_sealed_snapshot(policy(path), req, out, sealed.manifest_digest)
    assert reloaded.manifest_digest == sealed.manifest_digest
    assert (sealed.files_root / "src/app.py").read_bytes() == INERT_FILES["src/app.py"]


# ------------------------------------------------------------ commit input


@pytest.mark.parametrize("selector", ["HEAD", "main", "refs/heads/main", "HEAD~0", ""])
def test_symbolic_refs_rejected(repo: tuple[Path, str], out: Path, selector: str) -> None:
    with pytest.raises(SnapshotError) as exc:
        seal_snapshot(policy(repo[0]), request(selector), out)
    expect(Code.INVALID_COMMIT_ID, exc)
    assert_no_output(out)


def test_abbreviated_and_uppercase_ids_rejected(repo: tuple[Path, str], out: Path) -> None:
    path, commit = repo
    for selector in (commit[:12], commit.upper(), commit + "^{tree}", commit + "0"):
        with pytest.raises(SnapshotError) as exc:
            seal_snapshot(policy(path), request(selector), out)
        expect(Code.INVALID_COMMIT_ID, exc)


def test_missing_commit(repo: tuple[Path, str], out: Path) -> None:
    with pytest.raises(SnapshotError) as exc:
        seal_snapshot(policy(repo[0]), request("0" * 40), out)
    expect(Code.SOURCE_UNAVAILABLE, exc)
    assert_no_output(out)


def test_non_commit_objects_rejected(repo: tuple[Path, str], out: Path) -> None:
    path, commit = repo
    git(path, "tag", "-a", "v1", "-m", "annotated", commit)
    objects = [
        git(path, "rev-parse", f"{commit}^{{tree}}"),
        git(path, "rev-parse", f"{commit}:README.md"),
        git(path, "rev-parse", "refs/tags/v1"),
    ]
    for oid in objects:
        with pytest.raises(SnapshotError) as exc:
            seal_snapshot(policy(path), request(oid), out)
        expect(Code.INVALID_OBJECT_TYPE, exc)
    assert_no_output(out)


# ------------------------------------------------------------ source approval


def test_unapproved_source_ids(repo: tuple[Path, str], out: Path) -> None:
    for source_id in ("other", "../fixture", "Fixture"):
        with pytest.raises(SnapshotError) as exc:
            seal_snapshot(policy(repo[0]), request(repo[1], source_id=source_id), out)
        expect(Code.UNAPPROVED_SOURCE, exc)


def test_symlinked_or_relative_root_rejected(repo: tuple[Path, str], out: Path, tmp_path: Path) -> None:
    link = tmp_path / "link"
    link.symlink_to(repo[0])
    for root in (link, Path("source")):
        with pytest.raises(SnapshotError) as exc:
            seal_snapshot(SourcePolicy({"fixture": root}), request(repo[1]), out)
        expect(Code.UNAPPROVED_SOURCE, exc)


def test_non_repository_is_not_discovered_upward(repo: tuple[Path, str], out: Path) -> None:
    plain = repo[0] / "src"
    with pytest.raises(SnapshotError) as exc:
        seal_snapshot(SourcePolicy({"fixture": plain}), request(repo[1]), out)
    expect(Code.UNSUPPORTED_SOURCE, exc)


def test_gitdir_redirects_rejected(repo: tuple[Path, str], out: Path, tmp_path: Path) -> None:
    worktree = tmp_path / "wt"
    git(repo[0], "worktree", "add", "-q", str(worktree), repo[1])
    with pytest.raises(SnapshotError) as exc:
        seal_snapshot(SourcePolicy({"fixture": worktree}), request(repo[1]), out)
    expect(Code.UNSUPPORTED_SOURCE, exc)

    (repo[0] / ".git/objects/info/alternates").write_text("/nonexistent/objects\n")
    with pytest.raises(SnapshotError) as exc:
        seal_snapshot(policy(repo[0]), request(repo[1]), out)
    expect(Code.UNSUPPORTED_SOURCE, exc)


# ------------------------------------------------------------ unsafe entries


def crafted(path: Path, entries: list[tuple[str, bytes, str]]) -> str:
    return commit_tree(path, raw_tree(path, sorted(entries, key=lambda e: e[1])))


@pytest.mark.parametrize(
    ("name", "code"),
    [
        (b".git", Code.UNSAFE_ENTRY),
        (b".GIT", Code.UNSAFE_ENTRY),
        (b".git.", Code.UNSAFE_ENTRY),
        (b".git ", Code.UNSAFE_ENTRY),
        (b"GIT~1", Code.UNSAFE_ENTRY),
        (b"..", Code.UNSAFE_ENTRY),
        (b".", Code.UNSAFE_ENTRY),
        (b"a\\b", Code.UNSAFE_ENTRY),
        (b"bell\x07", Code.UNSAFE_ENTRY),
        (b"bad\xff", Code.UNSAFE_ENTRY),
        (b"x" * 256, Code.UNSAFE_ENTRY),
    ],
)
def test_unsafe_names_reject_whole_export(
    repo: tuple[Path, str], out: Path, name: bytes, code: SnapshotErrorCode
) -> None:
    path = repo[0]
    blob = hash_object(path, b"inert\n")
    ok = hash_object(path, b"fine\n")
    commit = crafted(path, [("100644", name, blob), ("100644", b"ok.txt", ok)])
    with pytest.raises(SnapshotError) as exc:
        seal_snapshot(policy(path), request(commit), out)
    expect(code, exc)
    assert_no_output(out)


def test_reserved_name_in_subdirectory(repo: tuple[Path, str], out: Path) -> None:
    path = repo[0]
    blob = hash_object(path, b"[core]\n")
    inner = raw_tree(path, [("100644", b"config", blob)])
    dot_git = raw_tree(path, [("40000", b".Git", inner)])
    commit = crafted(path, [("40000", b"vendor", dot_git)])
    with pytest.raises(SnapshotError) as exc:
        seal_snapshot(policy(path), request(commit), out)
    expect(Code.UNSAFE_ENTRY, exc)


def test_symlink_entry_rejected(repo: tuple[Path, str], out: Path) -> None:
    path = repo[0]
    target = hash_object(path, b"/etc/passwd")
    commit = crafted(path, [("120000", b"leak", target)])
    with pytest.raises(SnapshotError) as exc:
        seal_snapshot(policy(path), request(commit), out)
    expect(Code.UNSAFE_ENTRY, exc)
    assert_no_output(out)


def test_gitlink_rejected(repo: tuple[Path, str], out: Path) -> None:
    path, commit = repo
    crafted_commit = crafted(path, [("160000", b"submodule", commit)])
    with pytest.raises(SnapshotError) as exc:
        seal_snapshot(policy(path), request(crafted_commit), out)
    expect(Code.UNSUPPORTED_ENTRY, exc)


@pytest.mark.parametrize(
    "entries",
    [
        [(b"README", b"a"), (b"readme", b"b")],
        [(b"caf\xc3\xa9", b"a"), (b"cafe\xcc\x81", b"b")],  # NFC vs NFD
        [(b"dup", b"a"), (b"dup", b"b")],
    ],
)
def test_path_collisions_rejected(
    repo: tuple[Path, str], out: Path, entries: list[tuple[bytes, bytes]]
) -> None:
    path = repo[0]
    tree = [("100644", name, hash_object(path, data)) for name, data in entries]
    commit = commit_tree(path, raw_tree(path, tree))
    with pytest.raises(SnapshotError) as exc:
        seal_snapshot(policy(path), request(commit), out)
    expect(Code.UNSAFE_ENTRY, exc)


def test_file_directory_collision_rejected(repo: tuple[Path, str], out: Path) -> None:
    path = repo[0]
    blob = hash_object(path, b"x\n")
    sub = raw_tree(path, [("100644", b"b", blob)])
    commit = crafted(path, [("100644", b"A", blob), ("40000", b"a", sub)])
    with pytest.raises(SnapshotError) as exc:
        seal_snapshot(policy(path), request(commit), out)
    expect(Code.UNSAFE_ENTRY, exc)


# ------------------------------------------------------------ no execution


def test_hooks_filters_and_config_never_execute(repo: tuple[Path, str], out: Path) -> None:
    path, _ = repo
    canary = path.parent / "CANARY"
    touch = f"touch {canary}"
    (path / ".gitattributes").write_bytes(b"* filter=evil diff=evil\n")
    git(path, "add", ".gitattributes")
    git(path, "commit", "-qm", "attributes")
    commit = git(path, "rev-parse", "HEAD")
    # Plant hooks and config only after fixture commits, so any firing is the engine's.
    hooks = path / ".git/hooks"
    for hook in ("post-checkout", "pre-commit", "reference-transaction", "post-index-change"):
        (hooks / hook).write_text(f"#!/bin/sh\n{touch}\n")
        (hooks / hook).chmod(0o755)
    included = path.parent / "included.cfg"
    included.write_text(f"[core]\n\tpager = {touch}\n")
    for key, value in (
        ("filter.evil.smudge", touch),
        ("filter.evil.clean", touch),
        ("filter.evil.process", touch),
        ("filter.evil.required", "true"),
        ("diff.evil.textconv", touch),
        ("core.fsmonitor", touch),
        ("core.hooksPath", str(hooks)),
        ("core.sshCommand", touch),
        ("include.path", str(included)),
    ):
        git(path, "config", key, value)
    assert not canary.exists()

    sealed = seal_snapshot(policy(path), request(commit), out)
    assert not canary.exists()
    assert (sealed.files_root / "src/app.py").read_bytes() == INERT_FILES["src/app.py"]


def test_replace_refs_ignored(repo: tuple[Path, str], out: Path) -> None:
    path, commit = repo
    original = git(path, "rev-parse", f"{commit}:README.md")
    git(path, "replace", original, hash_object(path, b"replaced\n"))
    sealed = seal_snapshot(policy(path), request(commit), out)
    assert (sealed.files_root / "README.md").read_bytes() == INERT_FILES["README.md"]


# ------------------------------------------------------------ resource bounds


@pytest.mark.parametrize(
    "limits",
    [
        IngestLimits(max_entries=3),
        IngestLimits(max_total_bytes=64),
        IngestLimits(max_path_bytes=12),
        IngestLimits(max_depth=2),
        IngestLimits(max_manifest_bytes=256),
    ],
)
def test_limits_fail_without_partial_output(
    repo: tuple[Path, str], out: Path, limits: IngestLimits
) -> None:
    with pytest.raises(SnapshotError) as exc:
        seal_snapshot(policy(repo[0]), request(repo[1]), out, limits)
    expect(Code.LIMIT_EXCEEDED, exc)
    assert_no_output(out)


def test_oversized_file_is_excluded_not_read(repo: tuple[Path, str], out: Path) -> None:
    sealed = seal_snapshot(policy(repo[0]), request(repo[1]), out,
                           IngestLimits(max_text_file_bytes=20))
    oversized = {e["path"] for e in sealed.manifest["exclusions"] if e["reason"] == "oversized"}
    assert "src/app.py" in oversized
    assert not (sealed.files_root / "src/app.py").exists()


def test_limits_bind_snapshot_identity(repo: tuple[Path, str], out: Path) -> None:
    req = request(repo[1])
    sealed = seal_snapshot(policy(repo[0]), req, out)
    with pytest.raises(SnapshotError) as exc:
        load_sealed_snapshot(policy(repo[0]), req, out, sealed.manifest_digest,
                             IngestLimits(max_entries=99))
    expect(Code.SNAPSHOT_CONFLICT, exc)


def test_invalid_limits_rejected() -> None:
    for bad in ({"max_entries": 0}, {"wall_seconds": -1}, {"max_depth": True}):
        with pytest.raises(ValueError):
            IngestLimits(**bad)


# ------------------------------------------------------------ sealed snapshot integrity


def test_retry_of_missing_snapshot_is_terminal(repo: tuple[Path, str], out: Path) -> None:
    with pytest.raises(SnapshotError) as exc:
        load_sealed_snapshot(policy(repo[0]), request(repo[1]), out, "sha256:" + "0" * 64)
    expect(Code.SNAPSHOT_MISSING, exc)


def test_same_scan_different_commit_conflicts(repo: tuple[Path, str], out: Path) -> None:
    path, commit = repo
    req = request(commit)
    sealed = seal_snapshot(policy(path), req, out)
    git(path, "commit", "-q", "--allow-empty", "-m", "next")
    other = git(path, "rev-parse", "HEAD")
    with pytest.raises(SnapshotError) as exc:
        seal_snapshot(policy(path), SnapshotRequest(req.scan_id, "fixture", other), out,
                      expected_manifest_digest=sealed.manifest_digest)
    expect(Code.SNAPSHOT_CONFLICT, exc)


def _writable(path: Path) -> None:
    path.chmod(path.stat().st_mode | 0o200)


@pytest.mark.parametrize("tamper", ["modify", "add", "remove", "symlink", "manifest"])
def test_tampered_snapshot_is_terminal(repo: tuple[Path, str], out: Path, tamper: str) -> None:
    req = request(repo[1])
    sealed = seal_snapshot(policy(repo[0]), req, out)
    target = sealed.files_root / "src/app.py"
    src_dir = target.parent
    if tamper == "modify":
        _writable(target)
        target.write_bytes(b"tampered\n")
        target.chmod(0o444)
    elif tamper == "add":
        _writable(src_dir)
        (src_dir / "extra.py").write_bytes(b"")
        (src_dir / "extra.py").chmod(0o444)
        src_dir.chmod(0o555)
    elif tamper == "remove":
        _writable(src_dir)
        target.unlink()
        src_dir.chmod(0o555)
    elif tamper == "symlink":
        _writable(src_dir)
        target.unlink()
        target.symlink_to("/etc/hostname")
        src_dir.chmod(0o555)
    else:
        manifest = sealed.files_root.parent / "manifest.json"
        _writable(manifest)
        manifest.write_bytes(manifest.read_bytes().replace(b"README.md", b"README.mx"))
    with pytest.raises(SnapshotError) as exc:
        load_sealed_snapshot(policy(repo[0]), req, out, sealed.manifest_digest)
    expect(Code.SNAPSHOT_CORRUPT, exc)
    with pytest.raises(SnapshotError) as exc:
        seal_snapshot(policy(repo[0]), req, out, expected_manifest_digest=sealed.manifest_digest)
    expect(Code.SNAPSHOT_CORRUPT, exc)


def test_planted_symlink_at_final_name_not_followed(
    repo: tuple[Path, str], out: Path, tmp_path: Path
) -> None:
    decoy = tmp_path / "decoy"
    decoy.mkdir()
    req = request(repo[1])
    (out / req.scan_id).symlink_to(decoy)
    with pytest.raises(SnapshotError) as exc:
        seal_snapshot(policy(repo[0]), req, out, expected_manifest_digest="sha256:" + "0" * 64)
    expect(Code.SNAPSHOT_CORRUPT, exc)
    assert os.listdir(decoy) == []


def test_staging_leftovers_are_never_reused(repo: tuple[Path, str], out: Path) -> None:
    req = request(repo[1])
    (out / f".staging-{req.scan_id}").mkdir()
    with pytest.raises(SnapshotError) as exc:
        load_sealed_snapshot(policy(repo[0]), req, out, "sha256:" + "0" * 64)
    expect(Code.SNAPSHOT_MISSING, exc)


@pytest.mark.parametrize("mode", [0o755, 0o750])
def test_shared_output_root_rejected(repo: tuple[Path, str], out: Path, mode: int) -> None:
    out.chmod(mode)
    with pytest.raises(SnapshotError) as exc:
        seal_snapshot(policy(repo[0]), request(repo[1]), out)
    expect(Code.UNSAFE_OUTPUT_ROOT, exc)


def test_non_uuid_scan_id_rejected(repo: tuple[Path, str], out: Path) -> None:
    for scan_id in ("../escape", str(uuid.uuid4()).upper(), "x"):
        with pytest.raises(SnapshotError):
            seal_snapshot(policy(repo[0]), SnapshotRequest(scan_id, "fixture", repo[1]), out)
    assert_no_output(out)


def test_separator_inside_entry_name_rejected(repo: tuple[Path, str], out: Path) -> None:
    path = repo[0]
    commit = crafted(path, [("100644", b"a/b", hash_object(path, b"x\n"))])
    with pytest.raises(SnapshotError) as exc:
        seal_snapshot(policy(path), request(commit), out)
    expect(Code.UNSAFE_ENTRY, exc)
    assert_no_output(out)


@pytest.mark.parametrize("mode", ["100664", "040000", "100600", "644"])
def test_non_canonical_modes_rejected(repo: tuple[Path, str], out: Path, mode: str) -> None:
    path = repo[0]
    commit = crafted(path, [(mode, b"f", hash_object(path, b"x\n"))])
    with pytest.raises(SnapshotError) as exc:
        seal_snapshot(policy(path), request(commit), out)
    expect(Code.UNSUPPORTED_ENTRY, exc)


def test_forged_self_consistent_snapshot_fails_recorded_digest(
    repo: tuple[Path, str], out: Path
) -> None:
    req = request(repo[1])
    sealed = seal_snapshot(policy(repo[0]), req, out)
    target = sealed.files_root / "README.md"
    forged = b"# forged\n"
    _writable(target)
    target.write_bytes(forged)
    target.chmod(0o444)
    body = dict(sealed.manifest)
    body["files"] = [
        dict(f, size=len(forged), sha256=hashlib.sha256(forged).hexdigest())
        if f["path"] == "README.md" else f
        for f in body["files"]
    ]
    body["totals"] = dict(body["totals"],
                          file_bytes=sum(f["size"] for f in body["files"]))
    body["content_digest"] = content_digest(body["files"], body["exclusions"])
    manifest = sealed.files_root.parent / "manifest.json"
    _writable(manifest)
    manifest.write_bytes(canonical_json(
        {"scan_id": req.scan_id, "manifest_digest": manifest_digest(body), "manifest": body}
    ))
    manifest.chmod(0o444)
    with pytest.raises(SnapshotError) as exc:
        load_sealed_snapshot(policy(repo[0]), req, out, sealed.manifest_digest)
    expect(Code.SNAPSHOT_CORRUPT, exc)


def test_staging_race_with_symlink_fails_closed(
    repo: tuple[Path, str], out: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    decoy = tmp_path / "decoy"
    decoy.mkdir()
    original = GitReader.read_blob
    swapped = False

    def racing_read(self: GitReader, oid: str, size: int, fmt: str) -> bytes:
        nonlocal swapped
        data = original(self, oid, size, fmt)
        if data == INERT_FILES["src/nested/util.js"] and not swapped:
            swapped = True
            (staging,) = out.glob(".staging-*")
            src = staging / "files/src"
            src.rename(staging / "files/moved")
            src.symlink_to(decoy)
        return data

    monkeypatch.setattr(GitReader, "read_blob", racing_read)
    with pytest.raises(SnapshotError) as exc:
        seal_snapshot(policy(repo[0]), request(repo[1]), out)
    expect(Code.OUTPUT_FAILURE, exc)
    assert swapped and os.listdir(decoy) == []
    assert_no_output(out)


def test_wall_time_exceeded_leaves_no_output(
    repo: tuple[Path, str], out: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    clock = iter([0.0] + [10_000.0] * 1000)
    monkeypatch.setattr("argus.snapshot.git_source.time.monotonic", lambda: next(clock))
    with pytest.raises(SnapshotError) as exc:
        seal_snapshot(policy(repo[0]), request(repo[1]), out)
    expect(Code.LIMIT_EXCEEDED, exc)
    assert_no_output(out)


GOLDEN_COMMIT = "0a5c2612724069fd30c97ab3cc964320f5362797"
GOLDEN_CONTENT = "sha256:8ea52f252ec449c9c1e4518f577ffc45419d7100c69ba53577ca72026f787693"
GOLDEN_MANIFEST = "sha256:493cf4e84dfaba8f7be929bb10552d8d191f5f6e35484c32e10aadf144bb4c17"


def test_golden_fixture_identity(repo: tuple[Path, str], out: Path) -> None:
    """Pinned across runs and hosts: catches manifest or digest format drift."""
    path, commit = repo
    assert commit == GOLDEN_COMMIT
    sealed = seal_snapshot(policy(path), request(commit), out)
    assert sealed.content_digest == GOLDEN_CONTENT
    assert sealed.manifest_digest == GOLDEN_MANIFEST
