"""Trusted-fixture-only host execution (owner decision 2026-12-17)."""

import inspect
import json
import re
import uuid
from pathlib import Path

import pytest

from argus.runtime import fixtures
from argus.scanner.semgrep import ScanError, resolve_execution, run_semgrep
from argus.snapshot import (
    SnapshotError,
    SnapshotErrorCode,
    SnapshotRequest,
    SourcePolicy,
)
from argus.snapshot.isolated import seal_snapshot_isolated
from tests.gitfixture import git, make_inert_repo
from tests.host_fixtures import (
    SCAN_FIXTURES,
    sealed_scan_fixture,
    symlink_rejection_commit,
)

ALLOWLIST = json.loads(fixtures.ALLOWLIST_FILE.read_text())
ENGINE = Path(__file__).resolve().parents[1] / "argus"


def test_allowlist_lists_exactly_the_reviewed_fixtures(tmp_path: Path) -> None:
    repo, inert = make_inert_repo(tmp_path / "inert")
    assert set(ALLOWLIST["ingestion_commits"]) == {inert, symlink_rejection_commit(repo)}
    built = {}
    for index, (name, files) in enumerate(SCAN_FIXTURES.items()):
        (tmp_path / f"scan{index}").mkdir()
        built[sealed_scan_fixture(tmp_path / f"scan{index}", files).content_digest] = name
    assert built == ALLOWLIST["scan_contents"]


def test_unlisted_commit_is_refused_before_anything_runs(tmp_path: Path) -> None:
    repo, _commit = make_inert_repo(tmp_path / "source")
    (repo / "extra.txt").write_text("not a reviewed fixture\n")
    git(repo, "add", "-A")
    git(repo, "commit", "-qm", "unreviewed")
    out = tmp_path / "out"
    out.mkdir(mode=0o700)
    execution = resolve_execution()
    request = SnapshotRequest(str(uuid.uuid4()), "fixture", git(repo, "rev-parse", "HEAD"))
    with pytest.raises(SnapshotError) as exc:
        seal_snapshot_isolated(SourcePolicy({"fixture": repo}), request, out, execution,
                               execution.digest())
    assert exc.value.code is SnapshotErrorCode.UNTRUSTED_REQUIRES_VM
    assert list(out.iterdir()) == []


def test_unlisted_content_is_refused_before_the_scanner_runs(tmp_path: Path) -> None:
    sealed = sealed_scan_fixture(tmp_path, {"app/new.py": "argus_scan_canary()\n"})
    execution = resolve_execution()
    with pytest.raises(ScanError, match="untrusted_requires_vm"):
        run_semgrep(sealed.files_root.parent.parent, sealed.scan_id, sealed.manifest_digest,
                    execution, execution.digest(), tmp_path / "artifact-never-read")


def test_no_caller_parameter_can_widen_the_allowlist() -> None:
    for entry in (seal_snapshot_isolated, run_semgrep):
        names = set(inspect.signature(entry).parameters)
        assert not {n for n in names if re.search("trust|allow|fixture|untrusted", n)}


def test_allowlist_must_be_well_formed(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    bad = tmp_path / "host-fixtures.json"
    bad.write_text(json.dumps({**ALLOWLIST, "ingestion_commits": {"HEAD": "symbolic"}}))
    monkeypatch.setattr(fixtures, "ALLOWLIST_FILE", bad)
    fixtures._allowlist.cache_clear()
    try:
        with pytest.raises(fixtures.UntrustedInput, match="malformed"):
            fixtures.require_fixture_commit("0" * 40)
    finally:
        fixtures._allowlist.cache_clear()


def test_in_process_export_is_not_reachable_from_engine_code() -> None:
    """``seal_snapshot`` parses the object store in the caller: tests and docs only."""
    callers = [str(path.relative_to(ENGINE)) for path in ENGINE.rglob("*.py")
               if re.search(r"\bseal_snapshot\(", path.read_text())]
    assert callers == ["snapshot/seal.py"]
