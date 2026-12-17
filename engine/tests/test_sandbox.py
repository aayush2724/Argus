"""Host product-runtime qualification (systemd user unit + bubblewrap) with inert probes.

These tests need a live user systemd manager and unprivileged user namespaces.
When unavailable they skip with the reason shown (pytest ``-rs``); a skip is not
containment evidence. Run them locally with:
``uv run --locked --no-sync python -m pytest -rs tests/test_sandbox.py``
"""

import json
import os
import socket
import subprocess
import threading
import uuid
from collections.abc import Iterator
from pathlib import Path

import pytest

from argus.runtime import sandbox
from argus.runtime.identity import resolve_identity
from argus.runtime.sandbox import (
    Bind,
    Outcome,
    ResourceLimits,
    RunResult,
    SandboxError,
    SandboxSpec,
    host_usr_symlinks,
    run_bounded,
    sandbox_available,
    session_environment,
)
from tests.livegate import live_gate

PROBE = Path(__file__).with_name("sandbox_probe.py")
REASON = sandbox_available()
live = live_gate(None if REASON is None else f"sandbox unavailable: {REASON}")

LIMITS = ResourceLimits(memory_bytes=64 * 1024 * 1024, tasks=8, cpu_percent=50,
                        runtime_seconds=20, scratch_bytes=4 * 1024 * 1024,
                        max_stdout_bytes=64 * 1024, max_stderr_bytes=4096)


IDENTITY = resolve_identity()


def _spec(mode: str, *args: str, limits: ResourceLimits = LIMITS,
          snapshot: Path | None = None, env: dict[str, str] | None = None) -> SandboxSpec:
    binds = [Bind(Path("/usr"), "/usr"), Bind(PROBE, "/probe/probe.py")]
    if snapshot is not None:
        binds.append(Bind(snapshot, "/snapshot"))
    return SandboxSpec("probe", ("/usr/bin/python3", "-I", "-S", "/probe/probe.py", mode, *args),
                       limits, IDENTITY, tuple(binds), host_usr_symlinks(), env or {})


def probe(mode: str, *args: str, limits: ResourceLimits = LIMITS, snapshot: Path | None = None,
          env: dict[str, str] | None = None, cancel: threading.Event | None = None) -> RunResult:
    result = run_bounded(_spec(mode, *args, limits=limits, snapshot=snapshot, env=env), cancel)
    assert result.cleanup.proven, result.cleanup
    return result


def _argus_units() -> list[str]:
    done = subprocess.run(["systemctl", "--user", "list-units", "--all", "--plain", "--no-legend",
                           "argus-*"], env=session_environment(), capture_output=True, text=True,
                          check=True)
    return [line.split()[0] for line in done.stdout.splitlines() if line.strip()]


def _unit_state(unit: str) -> str:
    done = subprocess.run(["systemctl", "--user", "show", "--property=ActiveState", "--", unit],
                          env=session_environment(), capture_output=True, text=True, check=False)
    return done.stdout.strip().partition("=")[2]


@pytest.fixture(scope="module")
def control_unit() -> Iterator[str]:
    """An unrelated workload that must survive every case below."""
    if REASON is not None:
        pytest.skip(f"sandbox unavailable: {REASON}")
    unit = f"argus-control-{uuid.uuid4()}.service"
    subprocess.run(["systemd-run", "--user", "--quiet", f"--unit={unit}",
                    "--property=RuntimeMaxSec=600", "/usr/bin/sleep", "600"],
                   env=session_environment(), check=True)
    yield unit
    assert _unit_state(unit) == "active", "unrelated control unit was disturbed"
    subprocess.run(["systemctl", "--user", "stop", "--", unit], env=session_environment(),
                   check=True)


def test_unavailable_runtime_fails_closed(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(sandbox, "sandbox_available", lambda: "forced for test")
    spec = SandboxSpec("probe", ("/usr/bin/true",), LIMITS, IDENTITY)
    with pytest.raises(SandboxError, match="unavailable"):
        run_bounded(spec)


def test_invalid_spec_rejected() -> None:
    for kind in ("Bad", "x" * 20, ""):
        with pytest.raises(SandboxError):
            run_bounded(SandboxSpec(kind, ("/usr/bin/true",), LIMITS, IDENTITY))


@live
def test_isolation_report(control_unit: str, tmp_path: Path) -> None:
    snapshot = tmp_path / "snapshot"
    snapshot.mkdir()
    (snapshot / "inert.txt").write_text("inert\n")
    listener = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    listener.bind(("127.0.0.1", 0))
    listener.listen(1)
    listener.settimeout(0.2)
    uid = os.getuid()
    canaries = ["/home", "/root", "/etc", "/var/run/docker.sock", "/run/docker.sock",
                f"/run/user/{uid}", f"/run/user/{uid}/bus", f"/run/user/{uid}/podman",
                "/run/podman/podman.sock", "/run/dbus/system_bus_socket", str(Path.home())]
    try:
        result = probe("report", snapshot=snapshot, env={
            "ARGUS_PROBE_PORT": str(listener.getsockname()[1]),
            "ARGUS_PROBE_PATHS": json.dumps(canaries),
        })
        with pytest.raises(TimeoutError):
            listener.accept()  # nothing from the sandbox reached the host listener
    finally:
        listener.close()
    assert result.outcome is Outcome.COMPLETED, result.stderr_tail
    report = json.loads(result.stdout)
    assert (report["uid"], report["gid"]) == (65534, 65534)
    # Exactly one mapped ID: a user-namespace view. On the host the process is still
    # the operator account, so the mount view (not file ownership) is the boundary.
    assert report["uid_map"][0] == "65534" and report["uid_map"][2] == "1"
    assert len(report["uid_map"]) == 3
    assert report["no_new_privs"] == "1"
    assert int(report["cap_eff"], 16) == 0 and int(report["cap_bnd"], 16) == 0
    assert report["interfaces"] == ["lo"]
    assert report["host_loopback"] == "ECONNREFUSED"
    assert not any(report["exists"].values()), report["exists"]
    assert set(report["root_entries"]) <= {"bin", "dev", "lib", "lib64", "probe", "proc", "sbin",
                                           "snapshot", "tmp", "usr"}
    # PWD is set by bwrap --chdir /tmp; nothing is inherited from the operator session.
    assert set(report["env_keys"]) <= {"HOME", "PATH", "LC_ALL", "PWD", "ARGUS_PROBE_PORT",
                                       "ARGUS_PROBE_PATHS"}
    assert report["write_root"] == "EROFS"
    assert report["write_ro_bind"] == "EROFS"
    assert report["write_scratch_small"] == "ok"
    assert report["write_scratch_over"] == "ENOSPC"
    assert report["snapshot"] == "inert\n"
    assert sorted(os.listdir(snapshot)) == ["inert.txt"]

    effective = result.effective
    assert effective["cgroup:memory.max"] == str(64 * 1024 * 1024)
    assert effective["cgroup:memory.swap.max"] == "0"
    assert effective["cgroup:pids.max"] == "8"
    assert effective["cgroup:cpu.max"] == "50000 100000"
    assert effective["NoNewPrivileges"] == "yes"
    assert effective["RuntimeMaxUSec"] == "20s"
    assert effective["SystemCallArchitectures"] == "native"
    assert effective["SystemCallErrorNumber"] == "1"  # EPERM
    # Positive identification: the exact unit cgroup under the expected slice.
    cleanup = result.cleanup
    assert cleanup.identified and cleanup.unit == result.unit
    assert cleanup.cgroup == effective["ControlGroup"]
    assert cleanup.cgroup.endswith(f"/app.slice/{result.unit}")
    assert result.memory_peak_bytes is not None and result.memory_peak_bytes > 0


@live
def test_syscall_policy(control_unit: str) -> None:
    result = probe("syscalls")
    assert result.outcome is Outcome.COMPLETED, result.stderr_tail
    report = json.loads(result.stdout)
    assert report.pop("seccomp") == "2"
    assert report.pop("inherited_fds") == []  # the start gate fd is closed before exec
    # --disable-userns: no further user namespaces (bwrap sets the namespace limit to 0).
    assert report.pop("unshare_user") in ("ENOSPC", "EPERM")
    assert report == {name: "EPERM" for name in report}, report


@live
def test_unexpected_placement_fails_closed(control_unit: str,
                                           monkeypatch: pytest.MonkeyPatch) -> None:
    real = sandbox._expected_cgroup
    monkeypatch.setattr(sandbox, "_expected_cgroup",
                        lambda unit: real(unit).replace("/app.slice/", "/other.slice/"))
    before = set(_argus_units())
    with pytest.raises(SandboxError, match="not in the expected cgroup") as exc:
        run_bounded(_spec("exit", "0"))
    assert "unit_absent=True" in str(exc.value)
    assert set(_argus_units()) == before  # the misplaced unit was stopped by exact name


@live
def test_before_start_sees_the_held_sandbox_view(control_unit: str, tmp_path: Path) -> None:
    snapshot = tmp_path / "snapshot"
    snapshot.mkdir()
    (snapshot / "inert.txt").write_text("inert\n")
    seen: list[list[str]] = []

    def inspect(root: Path) -> None:
        seen.append(sorted(os.listdir(root)))
        assert (root / "snapshot" / "inert.txt").read_text() == "inert\n"

    result = run_bounded(_spec("exit", "0", snapshot=snapshot), before_start=inspect)
    assert result.outcome is Outcome.COMPLETED and result.cleanup.proven
    assert "snapshot" in seen[0] and "home" not in seen[0]

    def refuse(_root: Path) -> None:
        raise RuntimeError("input verification failed")

    before = set(_argus_units())
    with pytest.raises(RuntimeError, match="input verification failed"):
        run_bounded(_spec("flood", "stdout", "1"), before_start=refuse)
    assert set(_argus_units()) == before


@live
def test_pid_limit_counted(control_unit: str) -> None:
    result = probe("forks", "20")
    assert result.outcome is Outcome.COMPLETED, result.stderr_tail
    counts = json.loads(result.stdout)
    assert counts["failed"] > 0 and counts["started"] < 8, counts


@live
@pytest.mark.oom
def test_memory_limit(control_unit: str) -> None:
    result = probe("memory", "256")
    assert result.outcome is Outcome.OOM
    assert result.systemd_result == "oom-kill"
    assert result.memory_peak_bytes is not None
    assert result.memory_peak_bytes <= LIMITS.memory_bytes


@live
def test_runtime_limit(control_unit: str) -> None:
    limits = ResourceLimits(**{**vars(LIMITS), "runtime_seconds": 2})
    result = probe("sleep", "60", limits=limits)
    assert result.outcome is Outcome.TIMEOUT
    assert result.systemd_result == "timeout"


@live
def test_cancellation(control_unit: str) -> None:
    cancel = threading.Event()
    threading.Timer(1.0, cancel.set).start()
    result = probe("sleep", "60", cancel=cancel)
    assert result.outcome is Outcome.CANCELLED


@live
def test_failure_exit_status_and_bounded_diagnostics(control_unit: str) -> None:
    result = probe("exit", "42")
    assert result.outcome is Outcome.FAILED and result.exit_status == 42
    assert b"probe failure diagnostic" in result.stderr_tail
    noisy = probe("flood", "stderr", "4")
    assert noisy.outcome is Outcome.COMPLETED and len(noisy.stderr_tail) == 4096


@live
def test_stdout_limit(control_unit: str) -> None:
    result = probe("flood", "stdout", "64")
    assert result.outcome is Outcome.OUTPUT_LIMIT
    assert len(result.stdout) == LIMITS.max_stdout_bytes
