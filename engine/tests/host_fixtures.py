"""The trusted development fixtures the restricted host runtime may process.

Every entry of ``argus/runtime/data/host-fixtures.json`` is built from these
definitions (deterministic: fixed author, committer and dates). The live tests
use them, and ``test_fixture_allowlist`` rebuilds each one and requires the
allowlist to list exactly their identities.
"""

import uuid
from pathlib import Path

from argus.snapshot import SnapshotRequest, SourcePolicy, seal_snapshot
from argus.snapshot.seal import SealedSnapshot
from tests.gitfixture import commit_tree, git, hash_object, raw_tree

SCAN_FIXTURE = {
    "app/hit.py": "def handler():\n    argus_scan_canary()\n",
    "app/control.py": "def handler():\n    argus_safe_control()\n",
    "app/notes.md": "argus_scan_canary()\n",
}
_LARGE_BODY = "".join(f"def f{i}(x):\n    return [y for y in x if y and argus_safe_control({i})]\n"
                      for i in range(12000))

SCAN_FIXTURES: dict[str, dict[str, str]] = {
    "semgrep canary (positive and negative control)": SCAN_FIXTURE,
    "semgrep parse error": {**SCAN_FIXTURE, "app/bad.py": "def (:\n"},
    "semgrep repository suppression": {**SCAN_FIXTURE,
                                       "app/quiet.py": "argus_scan_canary()  # nosemgrep\n"},
    "semgrep large input (timeout, memory, cancellation)": {"big0.py": _LARGE_BODY,
                                                             "big1.py": _LARGE_BODY},
}


def sealed_scan_fixture(tmp_path: Path, files: dict[str, str]) -> SealedSnapshot:
    """Seal a scan fixture in-process (the reference export; no untrusted input)."""
    repo = tmp_path / "source"
    repo.mkdir()
    git(repo, "init", "-q", "-b", "main")
    for rel, text in files.items():
        (repo / rel).parent.mkdir(parents=True, exist_ok=True)
        (repo / rel).write_text(text)
    git(repo, "add", "-A")
    git(repo, "commit", "-qm", "scan fixture")
    out = tmp_path / "snapshots"
    out.mkdir(mode=0o700)
    request = SnapshotRequest(str(uuid.uuid4()), "fixture", git(repo, "rev-parse", "HEAD"))
    return seal_snapshot(SourcePolicy({"fixture": repo}), request, out)


def symlink_rejection_commit(repo: Path) -> str:
    """Inert repository plus one crafted commit whose tree holds a symlink (rejected)."""
    return commit_tree(repo, raw_tree(repo, [("120000", b"leak", hash_object(repo, b"/etc"))]))
