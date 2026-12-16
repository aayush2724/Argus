"""Seal an immutable committed tree into a private per-scan snapshot.

Layout under an operator-owned 0700 ``snapshots_root``::

    <scan_id>/manifest.json   canonical manifest + snapshot digest
    <scan_id>/files/...       admitted committed text files, read-only

A snapshot is usable only after it is published under its final name and its
manifest, digest and every file hash verify. Staging directories are never
reused. A retry re-verifies and reuses the sealed snapshot; a missing or
corrupt sealed snapshot is terminal and is never silently re-exported.
"""

import ctypes
import ctypes.util
import errno
import hashlib
import json
import os
import shutil
import stat
import tempfile
import uuid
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

MANIFEST_VERSION = "1"
EXPORT_POLICY_VERSION = "argus.snapshot-export/1"
_DIGEST_DOMAIN = b"argus.snapshot-manifest.v1\0"
_MANIFEST_NAME = "manifest.json"
_FILES_DIR = "files"
_BINARY_SNIFF_BYTES = 8000
_ALLOWED_MODES = {"100644": False, "100755": True}
_MiB = 1024 * 1024


@dataclass(frozen=True)
class IngestLimits:
    """Snapshot bounds from docs/CAPACITY_OPERATIONS.md; path bounds are proposed."""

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


@dataclass(frozen=True)
class SnapshotRequest:
    scan_id: str
    source_id: str
    commit: str


@dataclass(frozen=True)
class SealedSnapshot:
    scan_id: str
    snapshot_digest: str
    files_root: Path
    manifest: dict[str, Any]
    reused: bool


def canonical_json(value: object) -> bytes:
    return json.dumps(
        value, sort_keys=True, separators=(",", ":"), ensure_ascii=False, allow_nan=False
    ).encode("utf-8")


def snapshot_digest(body: dict[str, Any]) -> str:
    return "sha256:" + hashlib.sha256(_DIGEST_DOMAIN + canonical_json(body)).hexdigest()


def _canonical_scan_id(scan_id: str) -> str:
    try:
        parsed = uuid.UUID(scan_id)
    except ValueError:
        raise SnapshotError(SnapshotErrorCode.SNAPSHOT_CONFLICT, "scan ID is not a UUID") from None
    if str(parsed) != scan_id:
        raise SnapshotError(SnapshotErrorCode.SNAPSHOT_CONFLICT, "scan ID is not canonical")
    return scan_id


def _check_output_root(root: Path) -> None:
    try:
        st = os.lstat(root)
    except OSError:
        raise SnapshotError(SnapshotErrorCode.UNSAFE_OUTPUT_ROOT, "snapshots root missing") from None
    if (
        not stat.S_ISDIR(st.st_mode)
        or st.st_uid != os.geteuid()
        or st.st_mode & 0o077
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
            view = memoryview(data)
            while view:
                view = view[os.write(fd, view):]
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
    """Remove only our own staging directory; never follows links."""
    if not os.path.lexists(staging):
        return
    for _dirpath, _dirs, _files, dir_fd in os.fwalk(staging, follow_symlinks=False):
        os.fchmod(dir_fd, 0o700)
    shutil.rmtree(staging)


_RENAME_NOREPLACE = 1
_AT_FDCWD = -100


def _publish(staging: str, final: Path) -> None:
    """Atomically publish; fail if the final name already exists."""
    libc = ctypes.CDLL(ctypes.util.find_library("c"), use_errno=True)
    renameat2 = getattr(libc, "renameat2", None)
    if renameat2 is None:
        raise SnapshotError(SnapshotErrorCode.UNSAFE_OUTPUT_ROOT, "renameat2 unavailable")
    result = renameat2(_AT_FDCWD, os.fsencode(staging), _AT_FDCWD, os.fsencode(final),
                       _RENAME_NOREPLACE)
    if result != 0:
        err = ctypes.get_errno()
        if err in (errno.EEXIST, errno.ENOTEMPTY):
            raise SnapshotError(SnapshotErrorCode.SNAPSHOT_CONFLICT, "snapshot already published")
        raise SnapshotError(SnapshotErrorCode.OUTPUT_FAILURE, f"publish failed ({errno.errorcode.get(err, err)})")


def _body(request: SnapshotRequest, object_format: str, limits: IngestLimits,
          files: list[dict[str, Any]], exclusions: list[dict[str, Any]]) -> dict[str, Any]:
    return {
        "manifest_version": MANIFEST_VERSION,
        "export_policy_version": EXPORT_POLICY_VERSION,
        "source_id": request.source_id,
        "commit": request.commit,
        "object_format": object_format,
        "limits": asdict(limits),
        "files": files,
        "exclusions": exclusions,
        "totals": {
            "files": len(files),
            "file_bytes": sum(item["size"] for item in files),
            "exclusions": len(exclusions),
        },
    }


def _export(policy: SourcePolicy, request: SnapshotRequest, limits: IngestLimits,
            staging: str) -> tuple[dict[str, Any], str]:
    validate_commit_id(request.commit, "sha256" if len(request.commit) == 64 else "sha1")
    git_dir = resolve_source(policy, request.source_id)
    deadline = Deadline(limits.wall_seconds)
    with GitReader(git_dir, deadline) as git:
        object_format = git.object_format()
        validate_commit_id(request.commit, object_format)
        root_tree = git.commit_tree(request.commit)
        entries = git.list_tree(root_tree, max_entries=limits.max_entries,
                                max_depth=limits.max_depth)
        planned = _plan(entries, limits)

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
                data = git.read_blob(item.entry.oid, item.size, object_format)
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
        deadline.remaining()

    body = _body(request, object_format, limits, files, exclusions)
    digest = snapshot_digest(body)
    document = canonical_json(
        {"scan_id": request.scan_id, "snapshot_digest": digest, "snapshot": body}
    )
    if len(document) > limits.max_manifest_bytes:
        raise SnapshotError(SnapshotErrorCode.LIMIT_EXCEEDED, "manifest size")
    _seal_tree(os.path.join(staging, _FILES_DIR))
    fd = os.open(os.path.join(staging, _MANIFEST_NAME),
                 os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW | os.O_CLOEXEC, 0o600)
    try:
        view = memoryview(document)
        while view:
            view = view[os.write(fd, view):]
        os.fchmod(fd, 0o444)
        os.fsync(fd)
    finally:
        os.close(fd)
    os.chmod(staging, 0o555)
    _fsync_dir(Path(staging))
    return body, digest


def seal_snapshot(policy: SourcePolicy, request: SnapshotRequest, snapshots_root: Path,
                  limits: IngestLimits | None = None) -> SealedSnapshot:
    """Export once, or verify and reuse the snapshot already sealed for this scan."""
    limits = limits or IngestLimits()
    _canonical_scan_id(request.scan_id)
    _check_output_root(snapshots_root)
    final = snapshots_root / request.scan_id
    if os.path.lexists(final):
        # Idempotent re-entry before the digest is recorded: verify, never re-export.
        return _verify_sealed(policy, request, snapshots_root, limits, expected_digest=None)

    staging = tempfile.mkdtemp(prefix=".staging-", dir=snapshots_root)
    try:
        body, digest = _export(policy, request, limits, staging)
        _publish(staging, final)
        _fsync_dir(snapshots_root)
    except BaseException as exc:
        _discard_staging(staging)
        if isinstance(exc, OSError):
            raise SnapshotError(SnapshotErrorCode.OUTPUT_FAILURE,
                                f"filesystem error ({errno.errorcode.get(exc.errno or 0, 'unknown')})"
                                ) from None
        raise
    return SealedSnapshot(request.scan_id, digest, final / _FILES_DIR, body, reused=False)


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
        fd = os.open(name, os.O_RDONLY | os.O_NOFOLLOW | os.O_CLOEXEC, dir_fd=dir_fd)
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
                         expected_digest: str, limits: IngestLimits | None = None
                         ) -> SealedSnapshot:
    """Verify the sealed snapshot for a retry against its recorded digest.

    Missing or corrupt sealed input is terminal; it is never re-exported.
    """
    return _verify_sealed(policy, request, snapshots_root, limits or IngestLimits(),
                          expected_digest=expected_digest)


def _verify_sealed(policy: SourcePolicy, request: SnapshotRequest, snapshots_root: Path,
                   limits: IngestLimits, *, expected_digest: str | None) -> SealedSnapshot:
    _canonical_scan_id(request.scan_id)
    if request.source_id not in policy.sources:
        raise SnapshotError(SnapshotErrorCode.UNAPPROVED_SOURCE, "source is not approved")
    _check_output_root(snapshots_root)
    final = snapshots_root / request.scan_id
    try:
        scan_fd = os.open(final, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW | os.O_CLOEXEC)
    except FileNotFoundError:
        raise SnapshotError(SnapshotErrorCode.SNAPSHOT_MISSING, "sealed snapshot missing") from None
    except OSError:
        raise _corrupt("sealed snapshot is not a directory") from None
    try:
        if sorted(os.listdir(scan_fd)) != [_FILES_DIR, _MANIFEST_NAME]:
            raise _corrupt("unexpected snapshot layout")
        raw = _read_regular(_MANIFEST_NAME, scan_fd, limits.max_manifest_bytes)
        try:
            document = json.loads(raw.decode("utf-8"), object_pairs_hook=_reject_duplicates)
            body = document["snapshot"]
            digest = document["snapshot_digest"]
        except (ValueError, KeyError, TypeError):
            raise _corrupt("manifest unreadable") from None
        if set(document) != {"scan_id", "snapshot_digest", "snapshot"}:
            raise _corrupt("unexpected manifest fields")
        if canonical_json(document) != raw or snapshot_digest(body) != digest:
            raise _corrupt("manifest digest mismatch")
        if expected_digest is not None and digest != expected_digest:
            raise _corrupt("snapshot digest differs from the recorded digest")
        if document["scan_id"] != request.scan_id:
            raise _corrupt("manifest belongs to another scan")
        identity = (body.get("source_id"), body.get("commit"), body.get("limits"),
                    body.get("export_policy_version"))
        if identity != (request.source_id, request.commit, asdict(limits), EXPORT_POLICY_VERSION):
            raise SnapshotError(SnapshotErrorCode.SNAPSHOT_CONFLICT,
                                "scan already sealed with a different source, commit or policy")
        expected = {item["path"]: item for item in body["files"]}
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
    return SealedSnapshot(request.scan_id, digest, final / _FILES_DIR, body, reused=True)
