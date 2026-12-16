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
from collections.abc import Iterator, Mapping
from dataclasses import dataclass
from pathlib import Path
from types import TracebackType
from typing import IO, Self

from argus.snapshot.errors import SnapshotError, SnapshotErrorCode

_OID_LENGTH = {"sha1": 40, "sha256": 64}
_HEX = re.compile(r"[0-9a-f]+")
_SOURCE_ID = re.compile(r"[a-z0-9][a-z0-9._-]{0,63}")
_MAX_STRUCTURAL_BYTES = 16 * 1024 * 1024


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


def resolve_source(policy: SourcePolicy, source_id: str) -> Path:
    """Return the approved Git directory for ``source_id``."""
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
    elif (root / "HEAD").is_file() and (root / "objects").is_dir():
        git_dir = root
    else:
        raise SnapshotError(SnapshotErrorCode.UNSUPPORTED_SOURCE, "not a Git repository")

    for name in ("objects", "refs"):
        try:
            is_dir = stat.S_ISDIR(os.lstat(git_dir / name).st_mode)
        except OSError:
            is_dir = False
        if not is_dir:
            raise SnapshotError(SnapshotErrorCode.UNSUPPORTED_SOURCE, f"{name} is not a directory")
    for redirect in ("commondir", "objects/info/alternates", "objects/info/http-alternates"):
        if os.path.lexists(git_dir / redirect):
            raise SnapshotError(
                SnapshotErrorCode.UNSUPPORTED_SOURCE, "object storage redirects outside the source"
            )
    return git_dir


class GitReader:
    """Hardened plumbing session bound to one Git directory and deadline."""

    def __init__(self, git_dir: Path, deadline: Deadline) -> None:
        self._git_dir = git_dir
        self._deadline = deadline
        self._git = _git_binary()
        self._home = tempfile.mkdtemp(prefix="argus-git-home-")
        self._batch: subprocess.Popen[bytes] | None = None
        self._batch_timer: threading.Timer | None = None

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

    def _run(self, *args: str, max_output: int = 4096) -> str:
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
        if code != 0 or len(out) > max_output:
            raise SnapshotError(SnapshotErrorCode.GIT_FAILURE, f"git {args[0]} failed")
        return out.decode("ascii", errors="strict").strip()

    def object_format(self) -> str:
        fmt = self._run("rev-parse", "--show-object-format")
        if fmt not in _OID_LENGTH:
            raise SnapshotError(SnapshotErrorCode.UNSUPPORTED_SOURCE, "unsupported object format")
        return fmt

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
        return self._read_body(size)

    def commit_tree(self, commit: str) -> str:
        """Require ``commit`` to be a commit object and return its root tree ID."""
        data = self._contents(commit, "commit", _MAX_STRUCTURAL_BYTES)
        first = data.split(b"\n", 1)[0].decode("ascii", errors="replace")
        kind, _, tree = first.partition(" ")
        if kind != "tree" or not _HEX.fullmatch(tree) or len(tree) != len(commit):
            raise SnapshotError(SnapshotErrorCode.GIT_FAILURE, "malformed commit object")
        return tree

    def read_blob(self, oid: str, expected_size: int, object_format: str) -> bytes:
        if self._request("contents", oid) != ("blob", expected_size):
            raise SnapshotError(SnapshotErrorCode.SOURCE_INTEGRITY, "blob changed during export")
        data = self._read_body(expected_size)
        digest = hashlib.new(object_format, b"blob %d\0" % expected_size + data).hexdigest()
        if digest != oid:
            raise SnapshotError(SnapshotErrorCode.SOURCE_INTEGRITY, "blob content does not match oid")
        return data

    def list_tree(self, root_tree: str, *, max_entries: int, max_depth: int) -> list[TreeEntry]:
        """Walk raw tree objects so every entry name is seen exactly as stored."""
        entries: list[TreeEntry] = []
        count = 0
        stack: list[tuple[str, bytes, int]] = [(root_tree, b"", 1)]
        while stack:
            tree_oid, prefix, depth = stack.pop()
            data = self._contents(tree_oid, "tree", _MAX_STRUCTURAL_BYTES)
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
                    object_type, size = self._request("info", oid)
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
