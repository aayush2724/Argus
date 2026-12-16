"""Trusted, inert Git fixtures built at test time (never checked in as nested repos)."""

import os
import subprocess
from pathlib import Path

FIXED_ENV = {
    "PATH": "/usr/bin:/bin",
    "LC_ALL": "C",
    "GIT_CONFIG_NOSYSTEM": "1",
    "GIT_CONFIG_GLOBAL": os.devnull,
    "GIT_AUTHOR_NAME": "Fixture",
    "GIT_AUTHOR_EMAIL": "fixture@example.invalid",
    "GIT_COMMITTER_NAME": "Fixture",
    "GIT_COMMITTER_EMAIL": "fixture@example.invalid",
    "GIT_AUTHOR_DATE": "2026-01-01T00:00:00Z",
    "GIT_COMMITTER_DATE": "2026-01-01T00:00:00Z",
}

INERT_FILES: dict[str, bytes] = {
    "README.md": b"# Inert fixture\n",
    "src/app.py": b"def handler(value):\n    return value\n",
    "src/nested/util.js": b"export const id = (x) => x;\n",
    "data/blob.bin": b"\x00\x01\x02binary",
    "data/latin1.txt": b"caf\xe9\n",
}


def git(repo: Path, *args: str, stdin: bytes | None = None) -> str:
    env = dict(FIXED_ENV, HOME=str(repo.parent))
    out = subprocess.run(
        ["git", "-C", str(repo), *args],
        input=stdin, env=env, check=True, capture_output=True,
    )
    return out.stdout.decode().strip()


def make_inert_repo(path: Path, object_format: str = "sha1") -> tuple[Path, str]:
    path.mkdir()
    git(path, "init", "-q", "-b", "main", f"--object-format={object_format}")
    for rel, data in INERT_FILES.items():
        target = path / rel
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(data)
    script = path / "scripts/run.sh"
    script.parent.mkdir()
    script.write_bytes(b"#!/bin/sh\necho inert\n")
    script.chmod(0o755)
    git(path, "add", "-A")
    git(path, "commit", "-q", "-m", "inert fixture")
    (path / "untracked.txt").write_bytes(b"not committed\n")
    return path, git(path, "rev-parse", "HEAD")


def hash_object(repo: Path, data: bytes, kind: str = "blob") -> str:
    return git(repo, "hash-object", "-w", "--literally", "-t", kind, "--stdin", stdin=data)


def raw_tree(repo: Path, entries: list[tuple[str, bytes, str]]) -> str:
    """Write a tree object verbatim, bypassing porcelain name/mode validation."""
    body = b"".join(
        mode.encode() + b" " + name + b"\0" + bytes.fromhex(oid) for mode, name, oid in entries
    )
    return hash_object(repo, body, "tree")


def commit_tree(repo: Path, tree: str) -> str:
    return git(repo, "commit-tree", tree, "-m", "crafted")
