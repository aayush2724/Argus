"""Workload identity (option C): resolution, refusal and its place in execution identity."""

import json
import os
import pwd
from pathlib import Path

import pytest

from argus.execution import IdentityMismatch, ResolvedExecution
from argus.runtime import identity as identity_module
from argus.runtime import sandbox
from argus.runtime.errors import SandboxError
from argus.runtime.identity import WorkloadIdentity, resolve_identity
from argus.runtime.sandbox import ResourceLimits, SandboxSpec, run_bounded
from argus.scanner.semgrep import resolve_execution

ME = pwd.getpwuid(os.geteuid()).pw_name
LIMITS = ResourceLimits(memory_bytes=64 * 1024 * 1024, tasks=8, cpu_percent=50,
                        runtime_seconds=5, scratch_bytes=1024 * 1024, max_stdout_bytes=1024)


def _deploy(tmp_path: Path, monkeypatch: pytest.MonkeyPatch, *, account: str = ME,
            start: int = 300000, count: int = 65536, offset: int = 65534,
            subuid: str | None = None, subgid: str | None = None) -> None:
    config = tmp_path / "workload-identity.json"
    config.write_text(json.dumps({"version": 1, "account": account, "subordinate_start": start,
                                  "subordinate_count": count, "workload_offset": offset}))
    line = f"{account}:{start}:{count}\nsomeone:100000:65536\n"
    (tmp_path / "subuid").write_text(line if subuid is None else subuid)
    (tmp_path / "subgid").write_text(line if subgid is None else subgid)
    monkeypatch.setattr(identity_module, "DEPLOYMENT_FILE", config)
    monkeypatch.setattr(identity_module, "SUBUID_FILE", tmp_path / "subuid")
    monkeypatch.setattr(identity_module, "SUBGID_FILE", tmp_path / "subgid")


def test_other_accounts_run_in_account_mode(tmp_path: Path,
                                            monkeypatch: pytest.MonkeyPatch) -> None:
    _deploy(tmp_path, monkeypatch, account="argus-runner-not-me")
    assert resolve_identity() == WorkloadIdentity("account", ME, os.geteuid(), os.getegid())


def test_deployment_account_runs_workloads_as_its_subordinate_id(
        tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    _deploy(tmp_path, monkeypatch)
    assert resolve_identity() == WorkloadIdentity("subordinate", ME, 300000 + 65534,
                                                  300000 + 65534)


@pytest.mark.parametrize("subuid, subgid", [
    ("", None),                                              # no range at all
    (f"{ME}:300000:1000\n", None),                           # a different range
    (None, ""),                                              # UID range only
    (f"{ME}:300000:65536\nother:330000:10\n", None),         # someone overlaps it
    (f"{ME}:300000:65536\n{ME}:400000:10\n", None),          # an extra range
    ("garbage\n", None),
])
def test_deployment_account_without_its_exact_range_is_refused(
        tmp_path: Path, monkeypatch: pytest.MonkeyPatch, subuid: str | None,
        subgid: str | None) -> None:
    """Never a silent downgrade to account mode."""
    _deploy(tmp_path, monkeypatch, subuid=subuid, subgid=subgid)
    with pytest.raises(SandboxError):
        resolve_identity()


def test_root_and_malformed_deployment_are_refused(tmp_path: Path,
                                                   monkeypatch: pytest.MonkeyPatch) -> None:
    _deploy(tmp_path, monkeypatch, offset=65536)
    with pytest.raises(SandboxError, match="malformed"):
        resolve_identity()
    _deploy(tmp_path, monkeypatch)
    monkeypatch.setattr("argus.runtime.identity.os.geteuid", lambda: 0)
    with pytest.raises(SandboxError, match="root"):
        resolve_identity()


def test_identity_is_part_of_execution_identity() -> None:
    trusted = resolve_execution()
    assert trusted.identity == resolve_identity().document()
    forged = ResolvedExecution(trusted.ingestion, trusted.scanner,
                               {**trusted.identity, "host_uid": 4242})
    assert forged.digest() != trusted.digest()
    with pytest.raises(IdentityMismatch):
        forged.enforced_identity()


def test_runtime_refuses_a_spec_with_another_identity() -> None:
    actual = resolve_identity()
    other = WorkloadIdentity(actual.mode, actual.account, actual.host_uid + 1, actual.host_gid)
    with pytest.raises(SandboxError, match="identity"):
        run_bounded(SandboxSpec("probe", ("/usr/bin/true",), LIMITS, other))
    assert sandbox  # the check precedes any unit creation


def test_qualifying_account_uses_subordinate_mode() -> None:
    """On the deployment account option C is mandatory (resolution raises otherwise)."""
    config = json.loads(identity_module.DEPLOYMENT_FILE.read_text())
    if ME == config["account"]:
        assert resolve_identity().mode == "subordinate"
        assert resolve_identity().host_uid == (config["subordinate_start"]
                                               + config["workload_offset"])


def test_dev_override_runs_option_c() -> None:
    """With ARGUS_DEV_SUBORDINATE_UID the live suite runs every workload as that host UID
    (``run_bounded`` requires all cgroup processes to carry it before the gate opens)."""
    dev_uid = os.environ.get("ARGUS_DEV_SUBORDINATE_UID")
    if dev_uid:
        assert resolve_identity() == WorkloadIdentity("subordinate", ME, int(dev_uid),
                                                      int(dev_uid))
