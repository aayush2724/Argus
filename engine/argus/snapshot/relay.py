"""Hash-anchored object relay between the sandboxed ingestion worker and the parent.

The worker is the only process that parses the untrusted Git object store
(packs, deltas, zlib). It has no writable host path: it writes one framed
stream of raw objects to stdout, which the parent spools to a hard-capped file.

The trusted parent then verifies every frame against its object ID, walks the
trees itself starting from the approved commit ID, applies the same admission
rules as the in-process export (``_plan``), classifies every blob from its
verified bytes and writes the snapshot. Each committed entry is reached only
through the hash chain anchored at the approved commit, so a compromised worker
cannot omit, modify, add or misclassify a committed file without the export
failing: a changed blob or tree changes its ID, which no longer matches its
parent tree or the commit. The worker's claims are never used.

Stream format ``argus-objects/1`` (ASCII headers, raw bodies)::

    argus-objects/1 <sha1|sha256>\n
    <commit|tree|blob> <hex oid> <decimal size>\n<size bytes>\n   (repeated)
    end\n                                                          (success)
    error <decimal size>\n<JSON {"code","detail"}>\n              (worker failure)
"""

import hashlib
import json
import os
from dataclasses import dataclass
from pathlib import Path
from typing import IO, Any

from argus.snapshot.errors import SnapshotError, SnapshotErrorCode
from argus.snapshot.git_source import (
    Deadline,
    GitReader,
    SourcePolicy,
    commit_root_tree,
    resolve_source,
    validate_commit_id,
    walk_tree,
)
from argus.snapshot.seal import (
    IngestLimits,
    SnapshotRequest,
    _materialize,
    _plan,
    _Planned,
)

MAGIC = b"argus-objects/1"
_TYPES = {b"commit", b"tree", b"blob"}
_OID_HEX = {"sha1": 40, "sha256": 64}
_MAX_HEADER = 128
_FRAME_OVERHEAD = 128  # header line plus body terminator, generously
_CHUNK = 1 << 20


MAX_COMMIT_BYTES = 16 * 1024 * 1024  # same structural bound as the Git reader


def _structural_cap(limits: IngestLimits) -> int:
    """Commit plus all trees: trees are bounded by ``max_manifest_bytes`` on every path."""
    return limits.max_manifest_bytes + MAX_COMMIT_BYTES


def stream_cap(limits: IngestLimits) -> int:
    """Hard byte cap of one relay stream: all blob bytes, all structural bytes and framing.

    There is at most one frame per tree entry plus the commit.
    """
    return (limits.max_total_bytes + _structural_cap(limits)
            + (limits.max_entries + 2) * _FRAME_OVERHEAD + 4096)


# ---------------------------------------------------------------- worker side


def emit_objects(policy: SourcePolicy, request: SnapshotRequest, limits: IngestLimits,
                 out: IO[bytes]) -> None:
    """Worker: relay the approved commit, its trees and every referenced object.

    Only bounds that keep the worker itself bounded are applied here; every
    admission rule is applied again (authoritatively) by the parent.
    """
    validate_commit_id(request.commit, "sha256" if len(request.commit) == 64 else "sha1")
    deadline = Deadline(limits.wall_seconds)
    git_dir = resolve_source(policy, request.source_id, deadline)
    with GitReader(git_dir, deadline) as git:
        object_format = git.object_format()
        validate_commit_id(request.commit, object_format)
        out.write(MAGIC + b" " + object_format.encode() + b"\n")
        commit = git.raw_object(request.commit, "commit")
        _frame(out, "commit", request.commit, commit)
        relayed: set[str] = set()
        total = 0

        def read_tree(oid: str) -> bytes:
            data = git.raw_object(oid, "tree")
            if oid not in relayed:
                relayed.add(oid)
                _frame(out, "tree", oid, data)
            return data

        entries = walk_tree(read_tree, git.info, commit_root_tree(commit, request.commit),
                            max_entries=limits.max_entries, max_depth=limits.max_depth,
                            max_tree_bytes=limits.max_manifest_bytes)
        for entry in entries:
            if entry.object_type == "commit" or entry.oid in relayed or entry.size is None:
                continue  # gitlinks have no object here; the parent rejects them
            total += entry.size
            if total > limits.max_total_bytes:
                raise SnapshotError(SnapshotErrorCode.LIMIT_EXCEEDED, "total snapshot bytes")
            relayed.add(entry.oid)
            out.write(b"%s %s %d\n" % (entry.object_type.encode("ascii"), entry.oid.encode(),
                                       entry.size))
            git.stream_object(entry.oid, entry.object_type, entry.size, out.write)
            out.write(b"\n")
        deadline.remaining()
    out.write(b"end\n")
    out.flush()


def emit_error(out: IO[bytes], code: str, detail: str) -> None:
    body = json.dumps({"code": code, "detail": detail[:200]}).encode()
    out.write(b"error %d\n%s\n" % (len(body), body))
    out.flush()


def _frame(out: IO[bytes], object_type: str, oid: str, data: bytes) -> None:
    out.write(b"%s %s %d\n" % (object_type.encode("ascii"), oid.encode(), len(data)))
    out.write(data)
    out.write(b"\n")


# ---------------------------------------------------------------- parent side


def _corrupt(detail: str) -> SnapshotError:
    return SnapshotError(SnapshotErrorCode.SNAPSHOT_CORRUPT, f"relayed objects: {detail}")


@dataclass(frozen=True)
class _Object:
    object_type: str
    offset: int
    size: int


class RelayIndex:
    """Hash-verified index of a spooled relay stream (never trusts the worker)."""

    def __init__(self, spool: Path, limits: IngestLimits) -> None:
        self._spool = spool
        self.objects: dict[str, _Object] = {}
        self.object_format = ""
        self.error: tuple[str, str] | None = None
        with open(spool, "rb") as handle:
            self._scan(handle, limits)

    def _scan(self, handle: IO[bytes], limits: IngestLimits) -> None:
        magic, _, fmt = handle.readline(_MAX_HEADER).rstrip(b"\n").partition(b" ")
        if magic != MAGIC or fmt.decode("ascii", "replace") not in _OID_HEX:
            raise _corrupt("missing stream header")
        self.object_format = fmt.decode()
        structural = blob_bytes = 0
        while True:
            header = handle.readline(_MAX_HEADER)
            if not header.endswith(b"\n"):
                raise _corrupt("truncated stream")
            parts = header.rstrip(b"\n").split(b" ")
            if parts == [b"end"]:
                if handle.read(1):
                    raise _corrupt("data after the end marker")
                return
            if len(parts) == 2 and parts[0] == b"error" and parts[1].isdigit():
                size = int(parts[1])
                body = handle.read(min(size, 4096) + 1)
                try:
                    reply = json.loads(body[:size])
                    self.error = (str(reply["code"]), str(reply["detail"]))
                except (ValueError, KeyError, TypeError):
                    self.error = ("isolation_failure", "malformed worker error")
                return
            if len(parts) != 3 or parts[0] not in _TYPES or not parts[2].isdigit():
                raise _corrupt("malformed frame header")
            object_type, oid, size = parts[0].decode(), parts[1].decode("ascii", "replace"), \
                int(parts[2])
            if len(oid) != _OID_HEX[self.object_format] or oid.strip("0123456789abcdef"):
                raise _corrupt("malformed object ID")
            if oid in self.objects:
                raise _corrupt("duplicate object")
            if object_type == "blob":
                blob_bytes += size
            else:
                structural += size
            if blob_bytes > limits.max_total_bytes or structural > _structural_cap(limits):
                raise SnapshotError(SnapshotErrorCode.LIMIT_EXCEEDED, "relayed object bytes")
            offset = handle.tell()
            digest = hashlib.new(self.object_format, b"%s %d\0" % (parts[0], size))
            remaining = size
            while remaining:
                chunk = handle.read(min(remaining, _CHUNK))
                if not chunk:
                    raise _corrupt("truncated object body")
                digest.update(chunk)
                remaining -= len(chunk)
            if handle.read(1) != b"\n":
                raise _corrupt("missing body terminator")
            if digest.hexdigest() != oid:
                raise _corrupt("object bytes do not match their ID")
            self.objects[oid] = _Object(object_type, offset, size)

    def read(self, oid: str, object_type: str, max_bytes: int) -> bytes:
        found = self.objects.get(oid)
        if found is None or found.object_type != object_type:
            raise _corrupt(f"{object_type} object missing")
        if found.size > max_bytes:
            raise SnapshotError(SnapshotErrorCode.LIMIT_EXCEEDED, f"{object_type} object size")
        with open(self._spool, "rb") as handle:
            handle.seek(found.offset)
            data = handle.read(found.size)
        # The spool is re-read here; hash the bytes actually used, not only those indexed,
        # so a rewrite of the spool after indexing (same offset and length) is refused.
        header = b"%s %d\0" % (object_type.encode("ascii"), found.size)
        if len(data) != found.size or \
                hashlib.new(self.object_format, header + data).hexdigest() != oid:
            raise _corrupt("spool changed after verification")
        return data

    def info(self, oid: str) -> tuple[str, int]:
        found = self.objects.get(oid)
        if found is None:
            raise _corrupt("referenced object missing")
        return found.object_type, found.size


def build_from_relay(spool: Path, staging: str, request: SnapshotRequest,
                     limits: IngestLimits) -> tuple[dict[str, Any], str]:
    """Parent: rebuild the snapshot from verified objects reachable from the approved commit.

    Raises ``SnapshotError`` for a worker-reported failure (its code is a claim
    that can only make the export fail), a missing, altered, unreferenced or
    duplicated object, or any admission rule.
    """
    index = RelayIndex(spool, limits)
    if index.error is not None:
        try:
            code = SnapshotErrorCode(index.error[0])
        except ValueError:
            code = SnapshotErrorCode.ISOLATION_FAILURE
        raise SnapshotError(code, index.error[1])
    validate_commit_id(request.commit, index.object_format)
    commit = index.read(request.commit, "commit", MAX_COMMIT_BYTES)
    reached = {request.commit}

    def read_tree(oid: str) -> bytes:
        reached.add(oid)
        return index.read(oid, "tree", limits.max_manifest_bytes)

    def info(oid: str) -> tuple[str, int]:
        reached.add(oid)
        return index.info(oid)

    entries = walk_tree(read_tree, info, commit_root_tree(commit, request.commit),
                        max_entries=limits.max_entries, max_depth=limits.max_depth,
                        max_tree_bytes=limits.max_manifest_bytes)
    planned = _plan(entries, limits)
    if set(index.objects) != reached:
        raise _corrupt("objects not reachable from the approved commit")

    def read_blob(item: _Planned) -> bytes:
        return index.read(item.entry.oid, "blob", limits.max_text_file_bytes)

    return _materialize(planned, read_blob, staging, request, index.object_format, limits)


def free_bytes(path: Path) -> int:
    st = os.statvfs(path)
    return st.f_bavail * st.f_frsize
