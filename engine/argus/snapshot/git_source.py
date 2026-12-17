"""Read-only Git object access for an operator-approved local source.

Only plumbing commands that read objects are used (rev-parse, cat-file without
--filters/--textconv, ls-tree). No checkout, archive, hook, filter, attribute,
submodule, replace-object, lazy-fetch or global/system configuration path is
involved. The Git directory is passed explicitly; discovery is never used.
"""

import hashlib
import os
import re
import shutil
import stat
import subprocess
import tempfile
import threading
import time
from collections.abc import Callable, Iterator, Mapping
from dataclasses import dataclass
from pathlib import Path
from types import TracebackType
from typing import IO, Self

from argus.snapshot.errors import SnapshotError, SnapshotErrorCode

_OID_LENGTH = {"sha1": 40, "sha256": 64}
_HEX = re.compile(r"[0-9a-f]+")
_SOURCE_ID = re.compile(r"[a-z0-9][a-z0-9._-]{0,63}")
_MAX_STRUCTURAL_BYTES = 16 * 1024 * 1024
MAX_OBJECT_STORE_ENTRIES = 1_000_000
# 2.36 adds cat-file --batch-command; 2.44 adds GIT_NO_LAZY_FETCH.
MIN_GIT_VERSION = (2, 44, 0)


@dataclass(frozen=True)
class SourcePolicy:
    """Operator-approved local sources keyed by stable source ID."""

    sources: Mapping[str, Path]


@dataclass(frozen=True)
class TreeEntry:
    mode: str
    object_type: str
    oid: str
    size: int | None
    raw_path: bytes


class Deadline:
    def __init__(self, seconds: float) -> None:
        self._end = time.monotonic() + seconds

    def remaining(self) -> float:
        left = self._end - time.monotonic()
        if left <= 0:
            raise SnapshotError(SnapshotErrorCode.LIMIT_EXCEEDED, "ingestion wall time")
        return left


def _git_binary() -> str:
    found = shutil.which("git", path="/usr/bin:/bin")
    if found is None:
        raise SnapshotError(SnapshotErrorCode.GIT_FAILURE, "git binary unavailable")
    return found


def _require_plain(path: Path, kind: str, *, optional: bool = False) -> None:
    """Require a real directory (``kind == 'dir'``) or regular file, never a link."""
    try:
        mode = os.lstat(path).st_mode
    except FileNotFoundError:
        if optional:
            return
        raise SnapshotError(SnapshotErrorCode.UNSUPPORTED_SOURCE, "required Git entry missing") from None
    ok = stat.S_ISDIR(mode) if kind == "dir" else stat.S_ISREG(mode)
    if not ok:
        raise SnapshotError(SnapshotErrorCode.UNSUPPORTED_SOURCE, "unsafe Git control entry")


def _check_object_store(git_dir: Path, deadline: Deadline | None) -> None:
    """Reject links, special files and promisor packs anywhere in the object store."""
    seen = 0
    for dirpath, dirnames, filenames in os.walk(git_dir / "objects", followlinks=False):
        for name in (*dirnames, *filenames):
            seen += 1
            if seen > MAX_OBJECT_STORE_ENTRIES:
                raise SnapshotError(SnapshotErrorCode.LIMIT_EXCEEDED, "object store entry count")
            mode = os.lstat(os.path.join(dirpath, name)).st_mode
            if not (stat.S_ISDIR(mode) or stat.S_ISREG(mode)):
                raise SnapshotError(SnapshotErrorCode.UNSUPPORTED_SOURCE,
                                    "link or special file in object store")
            if name.endswith(".promisor"):
                raise SnapshotError(SnapshotErrorCode.UNSUPPORTED_SOURCE,
                                    "partial-clone promisor pack")
        if deadline is not None:
            deadline.remaining()


def resolve_source(policy: SourcePolicy, source_id: str, deadline: Deadline | None = None
                   ) -> Path:
    """Return the approved, structurally safe Git directory for ``source_id``."""
    if not _SOURCE_ID.fullmatch(source_id) or source_id not in policy.sources:
        raise SnapshotError(SnapshotErrorCode.UNAPPROVED_SOURCE, "source is not approved")
    root = policy.sources[source_id]
    if not root.is_absolute():
        raise SnapshotError(SnapshotErrorCode.UNAPPROVED_SOURCE, "approved root must be absolute")
    try:
        root_stat = os.lstat(root)
    except OSError:
        raise SnapshotError(SnapshotErrorCode.SOURCE_UNAVAILABLE, "source root missing") from None
    # Reject symlinked roots and symlinked parents: the real path must be the approved path.
    if not stat.S_ISDIR(root_stat.st_mode) or os.path.realpath(root) != os.path.normpath(root):
        raise SnapshotError(SnapshotErrorCode.UNAPPROVED_SOURCE, "source root is not a real directory")

    dot_git = root / ".git"
    try:
        dot_git_stat = os.lstat(dot_git)
    except FileNotFoundError:
        dot_git_stat = None
    if dot_git_stat is not None:
        if not stat.S_ISDIR(dot_git_stat.st_mode):
            # gitdir: pointer files and symlinks redirect outside the approved root.
            raise SnapshotError(SnapshotErrorCode.UNSUPPORTED_SOURCE, ".git is not a directory")
        git_dir = dot_git
    else:
        try:
            bare = stat.S_ISREG(os.lstat(root / "HEAD").st_mode) and stat.S_ISDIR(
                os.lstat(root / "objects").st_mode)
        except OSError:
            bare = False
        if not bare:
            raise SnapshotError(SnapshotErrorCode.UNSUPPORTED_SOURCE, "not a Git repository")
        git_dir = root

    for name in ("objects", "refs"):
        _require_plain(git_dir / name, "dir")
    _require_plain(git_dir / "HEAD", "file")
    for name in ("config", "packed-refs", "shallow"):
        _require_plain(git_dir / name, "file", optional=True)
    for redirect in ("commondir", "objects/info/alternates", "objects/info/http-alternates",
                     "info/grafts"):
        if os.path.lexists(git_dir / redirect):
            raise SnapshotError(
                SnapshotErrorCode.UNSUPPORTED_SOURCE, "object storage redirects outside the source"
            )
    _check_object_store(git_dir, deadline)
    return git_dir


def parse_git_version(text: str) -> tuple[int, int, int]:
    match = re.fullmatch(r"git version (\d+)\.(\d+)\.(\d+)(?:[.\w-]*)", text.strip())
    if match is None:
        raise SnapshotError(SnapshotErrorCode.GIT_UNSUPPORTED, "unrecognized git version")
    major, minor, patch = (int(part) for part in match.groups())
    return major, minor, patch


class GitReader:
    """Hardened plumbing session bound to one Git directory and deadline."""

    def __init__(self, git_dir: Path, deadline: Deadline) -> None:
        self._git_dir = git_dir
        self._deadline = deadline
        self._git = _git_binary()
        self._home = tempfile.mkdtemp(prefix="argus-git-home-")
        self._batch: subprocess.Popen[bytes] | None = None
        self._batch_timer: threading.Timer | None = None
        self._format: str | None = None
        try:
            version = parse_git_version(self._run("version"))
        except BaseException:
            self.close()
            raise
        if version < MIN_GIT_VERSION:
            self.close()
            raise SnapshotError(SnapshotErrorCode.GIT_UNSUPPORTED,
                                "git {}.{}.{} is below the required {}.{}.{}".format(
                                    *version, *MIN_GIT_VERSION))
        self.git_version = version

    def __enter__(self) -> Self:
        return self

    def __exit__(
        self,
        exc_type: type[BaseException] | None,
        exc: BaseException | None,
        tb: TracebackType | None,
    ) -> None:
        self.close()

    def close(self) -> None:
        if self._batch_timer is not None:
            self._batch_timer.cancel()
        if self._batch is not None:
            self._batch.kill()
            self._batch.wait()
            for stream in (self._batch.stdin, self._batch.stdout):
                if stream is not None:
                    stream.close()
            self._batch = None
        shutil.rmtree(self._home, ignore_errors=True)

    def _env(self) -> dict[str, str]:
        return {
            "PATH": "/usr/bin:/bin",
            "HOME": self._home,
            "XDG_CONFIG_HOME": self._home,
            "LC_ALL": "C",
            "GIT_DIR": str(self._git_dir),
            "GIT_CEILING_DIRECTORIES": str(self._git_dir.parent),
            "GIT_CONFIG_NOSYSTEM": "1",
            "GIT_CONFIG_GLOBAL": os.devnull,
            "GIT_NO_REPLACE_OBJECTS": "1",
            "GIT_NO_LAZY_FETCH": "1",
            "GIT_TERMINAL_PROMPT": "0",
            "GIT_OPTIONAL_LOCKS": "0",
            "GIT_ATTR_NOSYSTEM": "1",
            "GIT_PROTOCOL_FROM_USER": "0",
        }

    def _argv(self, *args: str) -> list[str]:
        return [
            self._git,
            "--no-pager",
            "--no-replace-objects",
            f"--git-dir={self._git_dir}",
            "-c", f"core.hooksPath={os.devnull}",
            "-c", "core.fsmonitor=false",
            "-c", "protocol.allow=never",
            *args,
        ]

    def _spawn(self, *args: str) -> subprocess.Popen[bytes]:
        return subprocess.Popen(
            self._argv(*args),
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=subprocess.DEVNULL,
            env=self._env(),
            cwd=self._home,
            close_fds=True,
            start_new_session=True,
        )

    def _kill_timer(self, proc: subprocess.Popen[bytes]) -> threading.Timer:
        timer = threading.Timer(self._deadline.remaining(), proc.kill)
        timer.daemon = True
        timer.start()
        return timer

    def _run(self, *args: str, max_output: int = 4096,
             allowed_codes: tuple[int, ...] = (0,)) -> str:
        proc = self._spawn(*args)
        timer = self._kill_timer(proc)
        try:
            assert proc.stdin is not None and proc.stdout is not None
            proc.stdin.close()
            out = proc.stdout.read(max_output + 1)
            proc.stdout.close()
            code = proc.wait()
        finally:
            timer.cancel()
            proc.kill()
            proc.wait()
        self._deadline.remaining()
        if code not in allowed_codes or len(out) > max_output:
            raise SnapshotError(SnapshotErrorCode.GIT_FAILURE, f"git {args[0]} failed")
        return out.decode("ascii", errors="replace").strip()

    def object_format(self) -> str:
        fmt = self._run("rev-parse", "--show-object-format")
        if fmt not in _OID_LENGTH:
            raise SnapshotError(SnapshotErrorCode.UNSUPPORTED_SOURCE, "unsupported object format")
        partial = self._run_optional("config", "--local", "--get-regexp",
                                     r"^(extensions\.partialclone|remote\..*\.promisor)$")
        if partial:
            raise SnapshotError(SnapshotErrorCode.UNSUPPORTED_SOURCE, "partial-clone source")
        self._format = fmt
        return fmt

    def _run_optional(self, *args: str) -> str:
        """Like ``_run`` but exit status 1 (nothing found) yields an empty result."""
        return self._run(*args, allowed_codes=(0, 1))

    def _batch_proc(self) -> subprocess.Popen[bytes]:
        if self._batch is None:
            self._batch = self._spawn("cat-file", "--batch-command")
            self._batch_timer = self._kill_timer(self._batch)
        return self._batch

    def _request(self, command: str, oid: str) -> tuple[str, int]:
        proc = self._batch_proc()
        assert proc.stdin is not None and proc.stdout is not None
        try:
            proc.stdin.write(f"{command} {oid}\n".encode("ascii"))
            proc.stdin.flush()
        except BrokenPipeError:
            self._deadline.remaining()
            raise SnapshotError(SnapshotErrorCode.GIT_FAILURE, "cat-file exited") from None
        header = proc.stdout.readline(256)
        self._deadline.remaining()
        parts = header.decode("ascii", errors="replace").split()
        if len(parts) == 2 and parts[1] == "missing":
            raise SnapshotError(SnapshotErrorCode.SOURCE_UNAVAILABLE, "object is missing")
        if len(parts) != 3 or parts[0] != oid or not parts[2].isdigit():
            raise SnapshotError(SnapshotErrorCode.GIT_FAILURE, "unexpected cat-file response")
        return parts[1], int(parts[2])

    def _read_body(self, size: int) -> bytes:
        stdout: IO[bytes] | None = self._batch_proc().stdout
        assert stdout is not None
        data = stdout.read(size)
        trailer = stdout.read(1)
        self._deadline.remaining()
        if len(data) != size or trailer != b"\n":
            raise SnapshotError(SnapshotErrorCode.GIT_FAILURE, "truncated object stream")
        return data

    def _contents(self, oid: str, expected_type: str, max_bytes: int) -> bytes:
        """Read a small structural object; size is checked before any body is streamed."""
        object_type, size = self._request("info", oid)
        if object_type != expected_type:
            raise SnapshotError(SnapshotErrorCode.INVALID_OBJECT_TYPE, f"object is a {object_type}")
        if size > max_bytes:
            raise SnapshotError(SnapshotErrorCode.LIMIT_EXCEEDED, f"{expected_type} object size")
        if self._request("contents", oid) != (object_type, size):
            raise SnapshotError(SnapshotErrorCode.SOURCE_INTEGRITY, "object changed during export")
        data = self._read_body(size)
        if self._format is None:
            raise SnapshotError(SnapshotErrorCode.GIT_FAILURE, "object format not established")
        header = b"%s %d\0" % (object_type.encode("ascii"), size)
        if hashlib.new(self._format, header + data).hexdigest() != oid:
            raise SnapshotError(SnapshotErrorCode.SOURCE_INTEGRITY, "object does not match its ID")
        return data

    def raw_object(self, oid: str, expected_type: str) -> bytes:
        """A hash-verified structural object (commit or tree) of at most 16 MiB."""
        return self._contents(oid, expected_type, _MAX_STRUCTURAL_BYTES)

    def info(self, oid: str) -> tuple[str, int]:
        return self._request("info", oid)

    def stream_object(self, oid: str, object_type: str, size: int,
                      sink: Callable[[bytes], object]) -> None:
        """Stream one object body in chunks to ``sink``, verifying its ID at the end.

        Memory stays bounded for large blobs. A mismatch raises after the bytes
        were passed on; consumers must verify independently (the parent does).
        """
        if self._format is None:
            raise SnapshotError(SnapshotErrorCode.GIT_FAILURE, "object format not established")
        if self._request("contents", oid) != (object_type, size):
            raise SnapshotError(SnapshotErrorCode.SOURCE_INTEGRITY, "object changed during export")
        stdout: IO[bytes] | None = self._batch_proc().stdout
        assert stdout is not None
        digest = hashlib.new(self._format, b"%s %d\0" % (object_type.encode("ascii"), size))
        remaining = size
        while remaining:
            chunk = stdout.read(min(remaining, 1 << 20))
            if not chunk:
                raise SnapshotError(SnapshotErrorCode.GIT_FAILURE, "truncated object stream")
            digest.update(chunk)
            sink(chunk)
            remaining -= len(chunk)
            self._deadline.remaining()
        if stdout.read(1) != b"\n" or digest.hexdigest() != oid:
            raise SnapshotError(SnapshotErrorCode.SOURCE_INTEGRITY, "object does not match its ID")

    def commit_tree(self, commit: str) -> str:
        """Require ``commit`` to be a commit object and return its root tree ID."""
        return commit_root_tree(self._contents(commit, "commit", _MAX_STRUCTURAL_BYTES), commit)

    def read_blob(self, oid: str, expected_size: int, object_format: str) -> bytes:
        if self._request("contents", oid) != ("blob", expected_size):
            raise SnapshotError(SnapshotErrorCode.SOURCE_INTEGRITY, "blob changed during export")
        data = self._read_body(expected_size)
        digest = hashlib.new(object_format, b"blob %d\0" % expected_size + data).hexdigest()
        if digest != oid:
            raise SnapshotError(SnapshotErrorCode.SOURCE_INTEGRITY, "blob content does not match oid")
        return data

    def list_tree(self, root_tree: str, *, max_entries: int, max_depth: int,
                  max_tree_bytes: int) -> list[TreeEntry]:
        """Walk raw tree objects so every entry name is seen exactly as stored."""
        return walk_tree(lambda oid: self._contents(oid, "tree", _MAX_STRUCTURAL_BYTES),
                         self.info, root_tree, max_entries=max_entries, max_depth=max_depth,
                         max_tree_bytes=max_tree_bytes)


def commit_root_tree(data: bytes, commit: str) -> str:
    """Root tree ID from a raw (already hash-verified) commit object."""
    first = data.split(b"\n", 1)[0].decode("ascii", errors="replace")
    kind, _, tree = first.partition(" ")
    if kind != "tree" or not _HEX.fullmatch(tree) or len(tree) != len(commit):
        raise SnapshotError(SnapshotErrorCode.GIT_FAILURE, "malformed commit object")
    return tree


def walk_tree(read_tree: Callable[[str], bytes], info: Callable[[str], tuple[str, int]],
              root_tree: str, *, max_entries: int, max_depth: int,
              max_tree_bytes: int) -> list[TreeEntry]:
    """Walk raw tree objects from ``root_tree``. Shared by the Git reader (worker or
    in-process export) and the trusted parent's verification of relayed objects, so
    every path applies identical bounds. Each tree is read once per occurrence."""
    entries: list[TreeEntry] = []
    count = 0
    tree_bytes = 0
    stack: list[tuple[str, bytes, int]] = [(root_tree, b"", 1)]
    while stack:
        tree_oid, prefix, depth = stack.pop()
        data = read_tree(tree_oid)
        tree_bytes += len(data)
        if tree_bytes > max_tree_bytes:
            raise SnapshotError(SnapshotErrorCode.LIMIT_EXCEEDED, "tree object bytes")
        for mode, name, oid in _parse_raw_tree(data, len(tree_oid) // 2):
            count += 1
            if count > max_entries:
                raise SnapshotError(SnapshotErrorCode.LIMIT_EXCEEDED, "tree entry count")
            if depth > max_depth:
                raise SnapshotError(SnapshotErrorCode.LIMIT_EXCEEDED, "path depth")
            path = prefix + name
            if mode == "40000":
                stack.append((oid, path + b"/", depth + 1))
            elif mode == "160000":
                entries.append(TreeEntry(mode, "commit", oid, None, path))
            else:
                object_type, size = info(oid)
                entries.append(TreeEntry(mode, object_type, oid, size, path))
    return entries


_CANONICAL_MODES = frozenset({"100644", "100755", "120000", "160000", "40000"})


def _parse_raw_tree(data: bytes, oid_bytes: int) -> Iterator[tuple[str, bytes, str]]:
    pos = 0
    while pos < len(data):
        space = data.find(b" ", pos)
        nul = data.find(b"\0", space + 1)
        if space < 0 or nul < 0 or nul + 1 + oid_bytes > len(data):
            raise SnapshotError(SnapshotErrorCode.GIT_FAILURE, "malformed tree object")
        mode = data[pos:space].decode("ascii", errors="replace")
        name = data[space + 1 : nul]
        oid = data[nul + 1 : nul + 1 + oid_bytes].hex()
        pos = nul + 1 + oid_bytes
        if not name or b"/" in name:
            raise SnapshotError(SnapshotErrorCode.UNSAFE_ENTRY, "separator inside a tree entry name")
        if mode not in _CANONICAL_MODES:
            raise SnapshotError(SnapshotErrorCode.UNSUPPORTED_ENTRY, "non-canonical entry mode")
        yield mode, name, oid


def validate_commit_id(commit: str, object_format: str) -> str:
    """Accept only a full lowercase hex object ID of the repository's format."""
    if len(commit) != _OID_LENGTH[object_format] or not _HEX.fullmatch(commit):
        raise SnapshotError(
            SnapshotErrorCode.INVALID_COMMIT_ID, "a full immutable commit ID is required"
        )
    return commit
