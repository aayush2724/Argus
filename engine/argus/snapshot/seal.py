"""Seal an immutable committed tree into a private per-scan snapshot.

Layout under an operator-owned 0700 ``snapshots_root``::

    <scan_id>/manifest.json         canonical manifest document
    <scan_id>/files/...             admitted committed text files, read-only
    .staging-<scan_id>-<random>/    in-progress export or relay spool; its holder keeps a flock

Identity (owner decision, ADR-004 D01):

* ``content_digest`` covers only what a consumer can read: export policy
  version, admitted files (path, size, sha256, executable) and exclusions
  (path, reason, size). Source, commit, object format and limits are excluded.
* ``manifest_digest`` covers the manifest body: provenance (source ID, commit,
  object format, blob IDs), content-shaping limits and ``content_digest``.
  It is the trusted digest a retry must present.
* ``wall_seconds`` is execution configuration. It is in neither digest and
  is not stored with the snapshot: consumers take it from the trusted resolved
  execution configuration, whose digest the scan execution digest covers.

A snapshot is usable only after publication under its final name and full
verification. A retry must present the recorded manifest digest; missing or
corrupt sealed input is terminal and is never silently re-exported.
"""

import ctypes
import ctypes.util
import errno
import fcntl
import hashlib
import json
import os
import re
import shutil
import stat
import tempfile
import uuid
from collections.abc import Callable
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Any

from argus.snapshot.errors import SnapshotError, SnapshotErrorCode
from argus.snapshot.git_source import (
    Deadline,
    GitReader,
    SourcePolicy,
    TreeEntry,
    resolve_source,
    validate_commit_id,
)
from argus.snapshot.paths import admit_path, collision_key

MANIFEST_VERSION = "2"
EXPORT_POLICY_VERSION = "argus.snapshot-export/1"
CONTENT_DOMAIN = b"argus.snapshot-content.v1\0"
MANIFEST_DOMAIN = b"argus.snapshot-manifest.v2\0"
_MANIFEST_NAME = "manifest.json"
_FILES_DIR = "files"
_BINARY_SNIFF_BYTES = 8000
_ALLOWED_MODES = {"100644": False, "100755": True}
_MiB = 1024 * 1024
_STAGING_RE = re.compile(
    r"\.staging-([0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12})-[a-z0-9_]{8}"
)
_DOCUMENT_KEYS = {"scan_id", "manifest_digest", "manifest"}



@dataclass(frozen=True)
class IngestLimits:
    """Owner-approved snapshot bounds (CAPACITY_OPERATIONS; path bounds 2026-12-16)."""

    max_entries: int = 100_000
    max_total_bytes: int = 512 * _MiB
    max_text_file_bytes: int = 2 * _MiB
    max_manifest_bytes: int = 16 * _MiB
    max_path_bytes: int = 1024
    max_depth: int = 64
    wall_seconds: int = 60

    def __post_init__(self) -> None:
        for name, value in asdict(self).items():
            if type(value) is not int or value <= 0:
                raise ValueError(f"{name} must be a positive integer")

    def content_limits(self) -> dict[str, int]:
        """Limits that can change exported content; recorded in the manifest digest."""
        values = asdict(self)
        del values["wall_seconds"]
        return values



@dataclass(frozen=True)
class SnapshotRequest:
    scan_id: str
    source_id: str
    commit: str


@dataclass(frozen=True)
class SealedSnapshot:
    scan_id: str
    content_digest: str
    manifest_digest: str
    files_root: Path
    manifest: dict[str, Any]
    reused: bool


def canonical_json(value: object) -> bytes:
    return json.dumps(
        value, sort_keys=True, separators=(",", ":"), ensure_ascii=False, allow_nan=False
    ).encode("utf-8")


def _sha256(domain: bytes, value: object) -> str:
    return "sha256:" + hashlib.sha256(domain + canonical_json(value)).hexdigest()


def content_identity(files: list[dict[str, Any]], exclusions: list[dict[str, Any]],
                     export_policy_version: str = EXPORT_POLICY_VERSION) -> dict[str, Any]:
    return {
        "export_policy_version": export_policy_version,
        "files": [{key: item[key] for key in ("path", "size", "sha256", "executable")}
                  for item in files],
        "exclusions": [{key: item[key] for key in ("path", "reason", "size")}
                       for item in exclusions],
    }


def content_digest(files: list[dict[str, Any]], exclusions: list[dict[str, Any]],
                   export_policy_version: str = EXPORT_POLICY_VERSION) -> str:
    return _sha256(CONTENT_DOMAIN, content_identity(files, exclusions, export_policy_version))


def manifest_digest(body: dict[str, Any]) -> str:
    return _sha256(MANIFEST_DOMAIN, body)


def _canonical_scan_id(scan_id: str) -> str:
    try:
        parsed = uuid.UUID(scan_id)
    except (ValueError, AttributeError, TypeError):
        raise SnapshotError(SnapshotErrorCode.SNAPSHOT_CONFLICT, "scan ID is not a UUID") from None
    if str(parsed) != scan_id:
        raise SnapshotError(SnapshotErrorCode.SNAPSHOT_CONFLICT, "scan ID is not canonical")
    return scan_id


def check_output_root(root: Path) -> None:
    try:
        st = os.lstat(root)
    except OSError:
        raise SnapshotError(SnapshotErrorCode.UNSAFE_OUTPUT_ROOT, "snapshots root missing") from None
    if (
        not stat.S_ISDIR(st.st_mode)
        or st.st_uid != os.geteuid()
        or st.st_mode & 0o077
        or not root.is_absolute()
        or os.path.realpath(root) != os.path.normpath(root)
    ):
        raise SnapshotError(
            SnapshotErrorCode.UNSAFE_OUTPUT_ROOT, "snapshots root must be a private real directory"
        )


# ---------------------------------------------------------------- export


@dataclass(frozen=True)
class _Planned:
    path: str
    entry: TreeEntry
    size: int
    executable: bool


def _plan(entries: list[TreeEntry], limits: IngestLimits) -> list[_Planned]:
    """Validate every entry before any byte is written."""
    planned: list[_Planned] = []
    file_keys: set[str] = set()
    dir_keys: set[str] = set()
    total = 0
    for entry in entries:
        path = admit_path(entry.raw_path, max_path_bytes=limits.max_path_bytes,
                          max_depth=limits.max_depth)
        if entry.mode == "120000":
            raise SnapshotError(SnapshotErrorCode.UNSAFE_ENTRY, "symbolic link entry")
        if entry.mode == "160000" or entry.object_type == "commit":
            raise SnapshotError(SnapshotErrorCode.UNSUPPORTED_ENTRY, "gitlink/submodule entry")
        if entry.mode not in _ALLOWED_MODES or entry.object_type != "blob":
            raise SnapshotError(SnapshotErrorCode.UNSUPPORTED_ENTRY, "unsupported entry mode")
        if entry.size is None:
            raise SnapshotError(SnapshotErrorCode.GIT_FAILURE, "blob size unavailable")
        total += entry.size
        if total > limits.max_total_bytes:
            raise SnapshotError(SnapshotErrorCode.LIMIT_EXCEEDED, "total snapshot bytes")

        key = collision_key(path)
        if key in file_keys or key in dir_keys:
            raise SnapshotError(SnapshotErrorCode.UNSAFE_ENTRY, "path collision")
        file_keys.add(key)
        parts = key.split("/")
        for depth in range(1, len(parts)):
            dir_keys.add("/".join(parts[:depth]))
        planned.append(_Planned(path, entry, entry.size, _ALLOWED_MODES[entry.mode]))
    if file_keys & dir_keys:
        raise SnapshotError(SnapshotErrorCode.UNSAFE_ENTRY, "path collision")
    planned.sort(key=lambda item: item.path.encode("utf-8"))
    return planned


def _exclusion_reason(data: bytes) -> str | None:
    if b"\0" in data[:_BINARY_SNIFF_BYTES]:
        return "binary"
    try:
        data.decode("utf-8", errors="strict")
    except UnicodeDecodeError:
        return "unsupported_encoding"
    return None


def _open_dir(name: str, dir_fd: int) -> int:
    return os.open(name, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW | os.O_CLOEXEC,
                   dir_fd=dir_fd)


def _write_all(fd: int, data: bytes) -> None:
    view = memoryview(data)
    while view:
        view = view[os.write(fd, view):]


def _write_file(files_fd: int, path: str, data: bytes) -> None:
    *parents, name = path.split("/")
    fds: list[int] = []
    current = files_fd
    try:
        for parent in parents:
            try:
                os.mkdir(parent, 0o700, dir_fd=current)
            except FileExistsError:
                pass
            current = _open_dir(parent, current)
            fds.append(current)
        fd = os.open(
            name,
            os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW | os.O_CLOEXEC,
            0o600,
            dir_fd=current,
        )
        try:
            _write_all(fd, data)
            os.fchmod(fd, 0o444)
            os.fsync(fd)
        finally:
            os.close(fd)
    finally:
        for opened in fds:
            os.close(opened)


def _seal_tree(top: str) -> None:
    """Make the staged tree read-only and durable, bottom-up."""
    for _dirpath, _dirs, _files, dir_fd in os.fwalk(top, topdown=False, follow_symlinks=False):
        os.fchmod(dir_fd, 0o555)
        os.fsync(dir_fd)


def _fsync_dir(path: Path) -> None:
    fd = os.open(path, os.O_RDONLY | os.O_DIRECTORY | os.O_CLOEXEC)
    try:
        os.fsync(fd)
    finally:
        os.close(fd)


def _discard_staging(staging: str) -> None:
    """Remove only a staging directory we own or have locked; never follows links."""
    if not os.path.lexists(staging) or os.path.islink(staging):
        return
    os.chmod(staging, 0o700)
    # Top-down: restore owner access to each real directory before descending, so
    # modes left by a (dead) worker cannot block removal. Links are never followed.
    for _dirpath, dirs, _files, dir_fd in os.fwalk(staging, follow_symlinks=False):
        for name in dirs:
            if stat.S_ISDIR(os.stat(name, dir_fd=dir_fd, follow_symlinks=False).st_mode):
                os.chmod(name, 0o700, dir_fd=dir_fd)
    shutil.rmtree(staging)


_RENAME_NOREPLACE = 1
_AT_FDCWD = -100


def _publish(staging: str, final: Path) -> None:
    """Atomically publish; fail if the final name already exists."""
    libc = ctypes.CDLL(ctypes.util.find_library("c"), use_errno=True)
    renameat2 = getattr(libc, "renameat2", None)
    if renameat2 is None:
        raise SnapshotError(SnapshotErrorCode.OUTPUT_FAILURE, "renameat2 unavailable")
    result = renameat2(_AT_FDCWD, os.fsencode(staging), _AT_FDCWD, os.fsencode(final),
                       _RENAME_NOREPLACE)
    if result != 0:
        err = ctypes.get_errno()
        if err in (errno.EEXIST, errno.ENOTEMPTY):
            raise SnapshotError(SnapshotErrorCode.SNAPSHOT_CONFLICT, "snapshot already published")
        raise SnapshotError(SnapshotErrorCode.OUTPUT_FAILURE,
                            f"publish failed ({errno.errorcode.get(err, err)})")


def _body(request: SnapshotRequest, object_format: str, limits: IngestLimits,
          files: list[dict[str, Any]], exclusions: list[dict[str, Any]]) -> dict[str, Any]:
    return {
        "manifest_version": MANIFEST_VERSION,
        "export_policy_version": EXPORT_POLICY_VERSION,
        "source_id": request.source_id,
        "commit": request.commit,
        "object_format": object_format,
        "content_limits": limits.content_limits(),
        "content_digest": content_digest(files, exclusions),
        "files": files,
        "exclusions": exclusions,
        "totals": {
            "files": len(files),
            "file_bytes": sum(item["size"] for item in files),
            "exclusions": len(exclusions),
        },
    }


def _materialize(planned: list[_Planned], read_blob: Callable[[_Planned], bytes],
                 staging: str, request: SnapshotRequest, object_format: str,
                 limits: IngestLimits) -> tuple[dict[str, Any], str]:
    """Classify, write and seal planned entries; shared by every export path.

    ``read_blob`` must return the hash-verified bytes of a planned entry. It is
    never called for oversized entries.
    """
    os.mkdir(os.path.join(staging, _FILES_DIR), 0o700)
    files_fd = os.open(os.path.join(staging, _FILES_DIR),
                       os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW | os.O_CLOEXEC)
    files: list[dict[str, Any]] = []
    exclusions: list[dict[str, Any]] = []
    try:
        for item in planned:
            if item.size > limits.max_text_file_bytes:
                exclusions.append({"path": item.path, "reason": "oversized",
                                   "size": item.size, "blob_oid": item.entry.oid})
                continue
            data = read_blob(item)
            reason = _exclusion_reason(data)
            if reason is not None:
                exclusions.append({"path": item.path, "reason": reason,
                                   "size": item.size, "blob_oid": item.entry.oid})
                continue
            _write_file(files_fd, item.path, data)
            files.append({"path": item.path, "size": item.size,
                          "sha256": hashlib.sha256(data).hexdigest(),
                          "executable": item.executable, "blob_oid": item.entry.oid})
    finally:
        os.close(files_fd)

    body = _body(request, object_format, limits, files, exclusions)
    digest = manifest_digest(body)
    document = canonical_json({"scan_id": request.scan_id, "manifest_digest": digest,
                               "manifest": body})
    if len(document) > limits.max_manifest_bytes:
        raise SnapshotError(SnapshotErrorCode.LIMIT_EXCEEDED, "manifest size")
    _seal_tree(os.path.join(staging, _FILES_DIR))
    fd = os.open(os.path.join(staging, _MANIFEST_NAME),
                 os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW | os.O_CLOEXEC, 0o600)
    try:
        _write_all(fd, document)
        os.fchmod(fd, 0o444)
        os.fsync(fd)
    finally:
        os.close(fd)
    os.chmod(staging, 0o555)
    _fsync_dir(Path(staging))
    return body, digest


def _export(policy: SourcePolicy, request: SnapshotRequest, limits: IngestLimits,
            staging: str) -> tuple[dict[str, Any], str]:
    """In-process export (trusted Git reader); the isolated path relays objects instead."""
    validate_commit_id(request.commit, "sha256" if len(request.commit) == 64 else "sha1")
    deadline = Deadline(limits.wall_seconds)
    git_dir = resolve_source(policy, request.source_id, deadline)
    with GitReader(git_dir, deadline) as git:
        object_format = git.object_format()
        validate_commit_id(request.commit, object_format)
        root_tree = git.commit_tree(request.commit)
        entries = git.list_tree(root_tree, max_entries=limits.max_entries,
                                max_depth=limits.max_depth,
                                max_tree_bytes=limits.max_manifest_bytes)
        planned = _plan(entries, limits)
        result = _materialize(
            planned, lambda item: git.read_blob(item.entry.oid, item.size, object_format),
            staging, request, object_format, limits)
        deadline.remaining()
    return result


def lock_staging(staging: str) -> int:
    """Hold a shared lock for the holder's lifetime; cleanup needs an exclusive one."""
    fd = os.open(staging, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW | os.O_CLOEXEC)
    try:
        fcntl.flock(fd, fcntl.LOCK_SH | fcntl.LOCK_NB)
    except OSError:
        os.close(fd)
        raise SnapshotError(SnapshotErrorCode.OUTPUT_FAILURE, "staging lock unavailable") from None
    return fd


def seal_snapshot(policy: SourcePolicy, request: SnapshotRequest, snapshots_root: Path,
                  limits: IngestLimits | None = None, *,
                  expected_manifest_digest: str | None = None) -> SealedSnapshot:
    """Export once; an already sealed scan is reused only against its recorded digest."""
    limits = limits or IngestLimits()
    _canonical_scan_id(request.scan_id)
    check_output_root(snapshots_root)
    final = snapshots_root / request.scan_id
    if os.path.lexists(final):
        if expected_manifest_digest is None:
            raise SnapshotError(SnapshotErrorCode.SNAPSHOT_CONFLICT,
                                "scan already sealed; retry requires the recorded digest")
        return load_sealed_snapshot(policy, request, snapshots_root, expected_manifest_digest,
                                    limits)

    staging = tempfile.mkdtemp(prefix=f".staging-{request.scan_id}-", dir=snapshots_root)
    lock_fd: int | None = None
    try:
        lock_fd = lock_staging(staging)
        body, digest = _export(policy, request, limits, staging)
        _publish(staging, final)
        _fsync_dir(snapshots_root)
    except BaseException as exc:
        _discard_staging(staging)
        if isinstance(exc, OSError):
            raise SnapshotError(
                SnapshotErrorCode.OUTPUT_FAILURE,
                f"filesystem error ({errno.errorcode.get(exc.errno or 0, 'unknown')})",
            ) from None
        raise
    finally:
        if lock_fd is not None:
            os.close(lock_fd)
    return SealedSnapshot(request.scan_id, body["content_digest"], digest, final / _FILES_DIR,
                          body, reused=False)


def publish_staging(staging: str, snapshots_root: Path, scan_id: str) -> None:
    _publish(staging, snapshots_root / scan_id)
    _fsync_dir(snapshots_root)


def discard_staging(staging: str) -> None:
    _discard_staging(staging)


def cleanup_abandoned_staging(snapshots_root: Path, *, scan_id: str | None = None) -> list[str]:
    """Remove unlocked ``.staging-<scan_id>-*`` directories only.

    Published snapshots, unrelated names, symlinks, foreign-owned entries and
    staging still locked by a live writer are never touched. Returns the
    removed names.
    """
    check_output_root(snapshots_root)
    if scan_id is not None:
        _canonical_scan_id(scan_id)
    removed: list[str] = []
    for name in sorted(os.listdir(snapshots_root)):
        match = _STAGING_RE.fullmatch(name)
        if match is None or (scan_id is not None and match.group(1) != scan_id):
            continue
        path = snapshots_root / name
        st = os.lstat(path)
        if not stat.S_ISDIR(st.st_mode) or st.st_uid != os.geteuid():
            continue
        try:
            fd = os.open(path, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW | os.O_CLOEXEC)
        except OSError:
            continue
        try:
            try:
                fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
            except BlockingIOError:
                continue  # live writer
            if os.fstat(fd).st_ino != st.st_ino:
                continue  # replaced between lstat and open
            _discard_staging(str(path))
            removed.append(name)
        finally:
            os.close(fd)
    if removed:
        _fsync_dir(snapshots_root)
    return removed


# ---------------------------------------------------------------- verify


def _corrupt(detail: str) -> SnapshotError:
    return SnapshotError(SnapshotErrorCode.SNAPSHOT_CORRUPT, detail)


def _reject_duplicates(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
    result: dict[str, Any] = {}
    for key, value in pairs:
        if key in result:
            raise _corrupt("duplicate manifest key")
        result[key] = value
    return result


def _read_regular(name: str, dir_fd: int, max_bytes: int) -> bytes:
    try:
        fd = os.open(name, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK | os.O_CLOEXEC,
                     dir_fd=dir_fd)
    except OSError:
        raise _corrupt("unreadable sealed entry") from None
    try:
        st = os.fstat(fd)
        if not stat.S_ISREG(st.st_mode) or st.st_mode & 0o222 or st.st_size > max_bytes:
            raise _corrupt("sealed entry is not a read-only regular file")
        with os.fdopen(os.dup(fd), "rb") as handle:
            data = handle.read(max_bytes + 1)
    finally:
        os.close(fd)
    if len(data) > max_bytes:
        raise _corrupt("sealed entry grew")
    return data


def _verify_files(files_fd: int, expected: dict[str, dict[str, Any]], max_bytes: int) -> None:
    seen: set[str] = set()
    for dirpath, dirnames, filenames, dir_fd in os.fwalk(".", dir_fd=files_fd,
                                                          follow_symlinks=False):
        if os.fstat(dir_fd).st_mode & 0o222:
            raise _corrupt("sealed directory is writable")
        for name in dirnames:
            if not stat.S_ISDIR(os.stat(name, dir_fd=dir_fd, follow_symlinks=False).st_mode):
                raise _corrupt("unexpected link in snapshot")
        for name in filenames:
            rel = os.path.normpath(os.path.join(dirpath, name))
            meta = expected.get(rel)
            if meta is None:
                raise _corrupt("unexpected file in snapshot")
            data = _read_regular(name, dir_fd, max_bytes)
            if len(data) != meta["size"] or hashlib.sha256(data).hexdigest() != meta["sha256"]:
                raise _corrupt("sealed file content changed")
            seen.add(rel)
    if seen != set(expected):
        raise _corrupt("sealed file missing")


def load_sealed_snapshot(policy: SourcePolicy, request: SnapshotRequest, snapshots_root: Path,
                         expected_manifest_digest: str, limits: IngestLimits | None = None
                         ) -> SealedSnapshot:
    """Verify a sealed snapshot for retry against its trusted recorded manifest digest.

    Missing or corrupt sealed input is terminal; it is never re-exported.
    """
    return verify_sealed(policy, request, snapshots_root, limits or IngestLimits(),
                         expected_manifest_digest=expected_manifest_digest)


def verify_sealed(policy: SourcePolicy, request: SnapshotRequest, snapshots_root: Path,
                  limits: IngestLimits, *, expected_manifest_digest: str | None
                  ) -> SealedSnapshot:
    """Full structural and hash verification; ``None`` is only for the sealing writer's parent."""
    if request.source_id not in policy.sources:
        raise SnapshotError(SnapshotErrorCode.UNAPPROVED_SOURCE, "source is not approved")
    sealed = _verify(snapshots_root, request.scan_id, limits, expected_manifest_digest)
    body = sealed.manifest
    identity = (body.get("source_id"), body.get("commit"), body.get("content_limits"),
                body.get("export_policy_version"))
    if identity != (request.source_id, request.commit, limits.content_limits(),
                    EXPORT_POLICY_VERSION):
        raise SnapshotError(SnapshotErrorCode.SNAPSHOT_CONFLICT,
                            "scan already sealed with a different source, commit or policy")
    return sealed


def verify_snapshot(snapshots_root: Path, scan_id: str, expected_manifest_digest: str,
                    limits: IngestLimits) -> SealedSnapshot:
    """Consumer entry point: verify a sealed scan against its trusted recorded digest.

    The trusted digest binds source, commit, object format and content limits,
    so no source policy is needed; the snapshot's limits must equal ``limits``.
    """
    sealed = _verify(snapshots_root, scan_id, limits, expected_manifest_digest)
    if sealed.manifest.get("content_limits") != limits.content_limits():
        raise SnapshotError(SnapshotErrorCode.SNAPSHOT_CONFLICT,
                            "snapshot content limits differ from the execution configuration")
    return sealed


def verify_files_view(view: Path, manifest: dict[str, Any], limits: IngestLimits) -> None:
    """Hash-verify a consumer's own mount view of ``files`` against a verified manifest."""
    try:
        fd = os.open(view, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW | os.O_CLOEXEC)
    except OSError:
        raise _corrupt("snapshot view unusable") from None
    try:
        _verify_files(fd, {item["path"]: item for item in manifest["files"]},
                      limits.max_text_file_bytes)
    finally:
        os.close(fd)


def _verify(snapshots_root: Path, scan_id: str, limits: IngestLimits,
            expected_manifest_digest: str | None) -> SealedSnapshot:
    _canonical_scan_id(scan_id)
    check_output_root(snapshots_root)
    final = snapshots_root / scan_id
    try:
        scan_fd = os.open(final, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW | os.O_CLOEXEC)
    except FileNotFoundError:
        raise SnapshotError(SnapshotErrorCode.SNAPSHOT_MISSING, "sealed snapshot missing") from None
    except OSError:
        raise _corrupt("sealed snapshot is not a directory") from None
    try:
        if os.fstat(scan_fd).st_mode & 0o222:
            raise _corrupt("sealed snapshot directory is writable")
        if sorted(os.listdir(scan_fd)) != [_FILES_DIR, _MANIFEST_NAME]:
            raise _corrupt("unexpected snapshot layout")
        raw = _read_regular(_MANIFEST_NAME, scan_fd, limits.max_manifest_bytes)
        try:
            document = json.loads(raw.decode("utf-8"), object_pairs_hook=_reject_duplicates)
            body = document["manifest"]
            digest = document["manifest_digest"]
            files = body["files"]
            exclusions = body["exclusions"]
        except (ValueError, KeyError, TypeError):
            raise _corrupt("manifest unreadable") from None
        if set(document) != _DOCUMENT_KEYS:
            raise _corrupt("unexpected manifest fields")
        if canonical_json(document) != raw or manifest_digest(body) != digest:
            raise _corrupt("manifest digest mismatch")
        try:
            recomputed = content_digest(files, exclusions, body["export_policy_version"])
        except (KeyError, TypeError):
            raise _corrupt("manifest unreadable") from None
        if recomputed != body.get("content_digest"):
            raise _corrupt("content digest mismatch")
        if expected_manifest_digest is not None and digest != expected_manifest_digest:
            raise _corrupt("manifest digest differs from the recorded digest")
        if document["scan_id"] != scan_id:
            raise _corrupt("manifest belongs to another scan")
        expected = {item["path"]: item for item in files}
        try:
            files_fd = os.open(_FILES_DIR, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW
                               | os.O_CLOEXEC, dir_fd=scan_fd)
        except OSError:
            raise _corrupt("files directory unusable") from None
        try:
            _verify_files(files_fd, expected, limits.max_text_file_bytes)
        finally:
            os.close(files_fd)
    finally:
        os.close(scan_fd)
    return SealedSnapshot(scan_id, body["content_digest"], digest, final / _FILES_DIR,
                          body, reused=True)
