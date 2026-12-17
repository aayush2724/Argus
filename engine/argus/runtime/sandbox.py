"""Bounded execution of one fixed, trusted command per transient user systemd unit.

Mechanism (host product runtime, no daemon socket):

* ``systemd-run --user --slice=app.slice`` creates ``argus-<kind>-<attempt uuid>.service``.
  Its cgroup enforces memory (no swap), tasks, CPU quota and a hard runtime;
  every descendant stays in that cgroup and is killed as a group. A seccomp
  deny-list (``SYSCALL_DENYLIST``) and native-architecture-only syscalls apply
  to the whole unit, bwrap included.
* ``bwrap`` inside the unit builds an empty read-only root containing only the
  declared read-only/writable binds, a size-bounded private ``/tmp`` scratch,
  new user/PID/IPC/UTS/network/cgroup namespaces (loopback only, no further
  user namespaces), a cleared environment, all capabilities dropped and
  ``no_new_privs``.
* Gated start: bwrap finishes its mounts, then blocks on a private FIFO passed
  in as fd 3. While it is held, the parent positively identifies the unit
  (systemd ``ControlGroup`` and the kernel's ``/proc/<pid>/cgroup`` must both
  equal the expected path, and the held process must own the gate and a
  sandbox root), captures the effective limits and may verify the sandbox's
  own view of its inputs. Unknown placement fails closed.
* ``RemainAfterExit`` keeps the unit until the parent has read its result and
  ``MemoryPeak``; the parent then stops exactly that unit and proves the unit
  and the identified cgroup are gone.

Host identity (``argus.runtime.identity``): in ``account`` mode UID 65534 inside
maps to the account that owns the user manager, so the mount view is the only
boundary. In ``subordinate`` mode (option C) a trusted helper outside the unit
creates a user namespace mapping sandbox UID/GID 65534 to one subordinate host
ID of the account, plus a private mount namespace with every bind source staged
on a private tmpfs at ``/mnt`` (paths under the account's private directories
stay reachable without widening any permission; the host never sees it). The
unit joins both with ``nsenter --setuid/--setgid 65534`` before the unchanged
bwrap, so every workload process runs as a host UID that owns nothing. While
the unit is held the parent requires every process in its cgroup to carry
exactly the recorded host UID and GID.
"""

import os
import re
import shutil
import stat
import subprocess
import tempfile
import threading
import time
import uuid
from collections.abc import Callable, Mapping
from dataclasses import dataclass, field
from enum import StrEnum
from functools import cache
from pathlib import Path

from argus.runtime.errors import PlacementError, SandboxError
from argus.runtime.identity import SANDBOX_ID, WorkloadIdentity, resolve_identity

__all__ = ["PlacementError", "SandboxError"]

_KIND = re.compile(r"[a-z][a-z0-9]{0,15}")
_SANDBOX_PATH = re.compile(r"/[A-Za-z0-9._/-]{0,255}")
_STOP_GRACE_SECONDS = 10
_CLEANUP_SECONDS = 10.0
_IDENTIFY_SECONDS = 10.0
_POLL_SECONDS = 0.05
_SLICE = "app.slice"
_GATE_FD = 3
_MiB = 1024 * 1024
# systemd-maintained groups (``systemd-analyze syscall-filter``) plus single calls.
# A deny-list, not parity with a container runtime's allow-list profile.
SYSCALL_DENYLIST = (
    "@clock", "@cpu-emulation", "@debug", "@keyring", "@module", "@obsolete", "@raw-io",
    "@reboot", "@swap", "bpf", "userfaultfd", "io_uring_setup", "io_uring_enter",
    "io_uring_register",
)


@dataclass(frozen=True)
class Bind:
    source: Path
    target: str
    writable: bool = False


@dataclass(frozen=True)
class ResourceLimits:
    memory_bytes: int
    tasks: int
    cpu_percent: int
    runtime_seconds: int
    scratch_bytes: int
    max_stdout_bytes: int
    max_stderr_bytes: int = 1 * _MiB

    def __post_init__(self) -> None:
        for name, value in vars(self).items():
            if type(value) is not int or value <= 0:
                raise ValueError(f"{name} must be a positive integer")


@dataclass(frozen=True)
class SandboxSpec:
    kind: str
    argv: tuple[str, ...]
    limits: ResourceLimits
    identity: WorkloadIdentity  # must equal ``resolve_identity()``; recorded in execution identity
    binds: tuple[Bind, ...] = ()
    symlinks: tuple[tuple[str, str], ...] = ()
    env: Mapping[str, str] = field(default_factory=dict)
    stdin: bytes = b""
    # Spool stdout to this new parent-owned file (created O_EXCL, 0600) instead of
    # memory; ``limits.max_stdout_bytes`` caps it exactly. ``RunResult.stdout`` is then empty.
    stdout_file: Path | None = None


class Outcome(StrEnum):
    COMPLETED = "completed"
    FAILED = "failed"
    TIMEOUT = "timeout"
    OOM = "oom"
    CANCELLED = "cancelled"
    OUTPUT_LIMIT = "output_limit"


@dataclass(frozen=True)
class CleanupProof:
    unit: str
    cgroup: str
    identified: bool  # placement was positively identified while the unit was held
    unit_absent: bool
    cgroup_absent: bool

    @property
    def proven(self) -> bool:
        return self.identified and self.unit_absent and self.cgroup_absent


@dataclass(frozen=True)
class RunResult:
    outcome: Outcome
    exit_status: int | None
    systemd_result: str
    stdout: bytes
    stderr_tail: bytes
    unit: str
    effective: Mapping[str, str]
    cleanup: CleanupProof
    memory_peak_bytes: int | None  # systemd MemoryPeak of the unit cgroup, if reported


# ---------------------------------------------------------------- host preconditions


def _tool(name: str) -> str:
    found = shutil.which(name, path="/usr/bin:/bin")
    if found is None:
        raise SandboxError(f"{name} unavailable")
    return found


def session_environment() -> dict[str, str]:
    """Validated user-manager coordinates; never the caller's full environment."""
    uid = os.getuid()
    runtime = os.environ.get("XDG_RUNTIME_DIR") or f"/run/user/{uid}"
    try:
        st = os.lstat(runtime)
        bus = os.lstat(os.path.join(runtime, "bus"))
    except OSError:
        raise SandboxError("user runtime directory or session bus unavailable") from None
    if (not stat.S_ISDIR(st.st_mode) or st.st_uid != uid or st.st_mode & 0o077
            or not stat.S_ISSOCK(bus.st_mode) or bus.st_uid != uid):
        raise SandboxError("user runtime directory is not private to the operator")
    return {
        "PATH": "/usr/bin:/bin",
        "LC_ALL": "C",
        "XDG_RUNTIME_DIR": runtime,
        "DBUS_SESSION_BUS_ADDRESS": f"unix:path={runtime}/bus",
    }


def _systemctl(*args: str, timeout: float = 15.0) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [_tool("systemctl"), "--user", *args],
        env=session_environment(), capture_output=True, text=True, timeout=timeout,
        check=False,
    )


def _show(unit: str, *props: str) -> dict[str, str]:
    if not unit.startswith("argus-") or "\n" in unit:
        raise SandboxError("refusing to inspect a non-Argus unit")
    done = _systemctl("show", *(f"--property={p}" for p in props), "--", unit)
    values: dict[str, str] = {}
    for line in done.stdout.splitlines():
        key, _, value = line.partition("=")
        values[key] = value
    return values


def host_usr_symlinks() -> tuple[tuple[str, str], ...]:
    """Mirror the host's merged-/usr top-level links (``/lib64`` differs by distro)."""
    links = []
    for name in ("/bin", "/sbin", "/lib", "/lib64"):
        if os.path.islink(name):
            target = os.readlink(name)
            if not target.startswith("/"):
                links.append((target, name))
    return tuple(links)


@cache
def _manager_cgroup() -> str:
    done = _systemctl("show", "--property=ControlGroup")
    group = done.stdout.strip().partition("=")[2]
    if done.returncode != 0 or not group.startswith("/"):
        raise SandboxError("user manager cgroup unavailable")
    return group


@cache
def sandbox_available() -> str | None:
    """Return ``None`` when usable, else a reason. Product code must fail closed."""
    try:
        for name in ("systemd-run", "systemctl", "bwrap", "unshare", "nsenter"):
            _tool(name)
        session_environment()
        _manager_cgroup()
        probe = subprocess.run(
            [_tool("bwrap"), "--unshare-all", "--unshare-user", "--disable-userns",
             "--uid", "65534", "--gid", "65534",
             "--ro-bind", "/usr", "/usr",
             *(arg for target, link in host_usr_symlinks() for arg in ("--symlink", target, link)),
             "--", "/usr/bin/true"],
            env={"PATH": "/usr/bin:/bin"}, capture_output=True, timeout=10, check=False,
        )
        if probe.returncode != 0:
            return "unprivileged user namespaces unavailable to bwrap"
    except (SandboxError, OSError, subprocess.SubprocessError) as exc:
        return str(exc) or type(exc).__name__
    return None




# ---------------------------------------------------------------- command construction


def _bwrap_argv(spec: SandboxSpec, sources: tuple[Path, ...] | None = None) -> list[str]:
    """``sources`` replaces each bind's host path (the staged mount points in subordinate mode)."""
    argv = [
        _tool("bwrap"),
        "--unshare-all", "--unshare-user", "--disable-userns",
        "--die-with-parent", "--new-session", "--clearenv",
        "--uid", "65534", "--gid", "65534", "--hostname", "argus", "--cap-drop", "ALL",
        "--proc", "/proc", "--dev", "/dev",
        "--size", str(spec.limits.scratch_bytes), "--tmpfs", "/tmp",
    ]
    made: list[str] = []
    for index, bind in enumerate(spec.binds):
        _check_bind(bind)
        # bwrap would create missing parents 0700; the parent verifies the held view
        # through /proc/<pid>/root, which in subordinate mode runs as another UID.
        parts = bind.target.strip("/").split("/")[:-1]
        for depth in range(1, len(parts) + 1):
            ancestor = "/" + "/".join(parts[:depth])
            if ancestor not in made and not any(ancestor == t or ancestor.startswith(t + "/")
                                                for t in (b.target for b in spec.binds[:index])):
                argv += ["--perms", "0755", "--dir", ancestor]
                made.append(ancestor)
        source = bind.source if sources is None else sources[index]
        argv += ["--bind" if bind.writable else "--ro-bind", str(source), bind.target]
    for target, link in spec.symlinks:
        argv += ["--symlink", target, link]
    env = {"HOME": "/tmp", "PATH": "/usr/bin", "LC_ALL": "C", **spec.env}
    for key, value in sorted(env.items()):
        argv += ["--setenv", key, value]
    argv += ["--chdir", "/tmp", "--remount-ro", "/", "--block-fd", str(_GATE_FD),
             "--", *spec.argv]
    return argv


def _check_bind(bind: Bind) -> None:
    if not bind.source.is_absolute() or not _SANDBOX_PATH.fullmatch(bind.target):
        raise SandboxError("bind paths must be absolute and simple")
    if not os.path.lexists(bind.source) or os.path.islink(bind.source):
        raise SandboxError("bind source missing or a symbolic link")


# Runs inside the helper's new user + mount namespace as namespace root (the
# account itself; never a workload). Stages each bind source on a private tmpfs.
_STAGE_SCRIPT = """
mount -t tmpfs -o mode=0755,size=64k,nosuid,nodev argus-stage /mnt
i=0
for src; do
  if [ -d "$src" ]; then mkdir "/mnt/b$i"; else : > "/mnt/b$i"; fi
  mount --bind "$src" "/mnt/b$i"
  i=$((i + 1))
done
echo ready
exec /usr/bin/cat >/dev/null
"""


class _Helper:
    """User + mount namespace holder for one subordinate-mode attempt (outside the unit)."""

    def __init__(self, spec: SandboxSpec) -> None:
        identity = spec.identity
        for bind in spec.binds:
            _check_bind(bind)
            if bind.writable:
                raise SandboxError("subordinate workloads get no writable host bind")
        uid, gid = os.geteuid(), os.getegid()
        self.proc = subprocess.Popen(
            [_tool("unshare"), "--user", "--mount", "--propagation", "private",
             f"--map-users=0:{uid}:1", f"--map-users={SANDBOX_ID}:{identity.host_uid}:1",
             f"--map-groups=0:{gid}:1", f"--map-groups={SANDBOX_ID}:{identity.host_gid}:1",
             "--", "/bin/sh", "-ec", _STAGE_SCRIPT, "sh", *(str(b.source) for b in spec.binds)],
            stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
            env={"PATH": "/usr/bin:/bin", "LC_ALL": "C"}, close_fds=True,
            start_new_session=True)
        assert self.proc.stdout is not None
        ready = threading.Event()
        line: list[bytes] = []

        def read() -> None:
            assert self.proc.stdout is not None
            line.append(self.proc.stdout.readline(64))
            ready.set()
        threading.Thread(target=read, daemon=True).start()
        if not ready.wait(_IDENTIFY_SECONDS) or line != [b"ready\n"]:
            self.close()
            raise SandboxError("workload identity namespace could not be prepared")
        self.sources = tuple(Path(f"/mnt/b{i}") for i in range(len(spec.binds)))
        self.prefix = [_tool("nsenter"), f"--user=/proc/{self.proc.pid}/ns/user",
                       f"--mount=/proc/{self.proc.pid}/ns/mnt",
                       "--setuid", str(SANDBOX_ID), "--setgid", str(SANDBOX_ID), "--"]

    def close(self) -> None:
        """End the holder (its namespaces go once the unit's processes are gone too)."""
        if self.proc.stdin is not None and not self.proc.stdin.closed:
            self.proc.stdin.close()
        try:
            self.proc.wait(timeout=_STOP_GRACE_SECONDS)
        except subprocess.TimeoutExpired:
            self.proc.kill()
            self.proc.wait()


def _systemd_argv(spec: SandboxSpec, unit: str, gate: Path,
                  helper: "_Helper | None" = None) -> list[str]:
    limits = spec.limits
    command = (_bwrap_argv(spec) if helper is None
               else helper.prefix + _bwrap_argv(spec, helper.sources))
    return [
        _tool("systemd-run"), "--user", "--quiet", "--wait", "--pipe", "--service-type=exec",
        f"--unit={unit}", f"--slice={_SLICE}", f"--description=Argus bounded {spec.kind}",
        f"--property=MemoryMax={limits.memory_bytes}",
        "--property=MemorySwapMax=0",
        f"--property=TasksMax={limits.tasks}",
        f"--property=CPUQuota={limits.cpu_percent}%",
        f"--property=RuntimeMaxSec={limits.runtime_seconds}",
        "--property=TimeoutStopSec=5",
        "--property=KillMode=control-group",
        "--property=OOMPolicy=kill",
        "--property=NoNewPrivileges=yes",
        "--property=RemainAfterExit=yes",
        f"--property=SystemCallFilter=~{' '.join(SYSCALL_DENYLIST)}",
        "--property=SystemCallErrorNumber=EPERM",
        "--property=SystemCallArchitectures=native",
        f"--property=OpenFile={gate}:gate:read-only",
        "--", *command,
    ]


# ---------------------------------------------------------------- execution


def _release_sink(out: "_Capture", sink_fd: int | None) -> bool:
    """Close the spool fd only once its writer thread has ended.

    A still-running writer could otherwise write into a reused descriptor
    number (a lock or another file). The fd is then deliberately left open.
    """
    if sink_fd is None:
        return True  # in-memory capture: nothing to reuse
    if out.thread.is_alive():
        return False
    os.fsync(sink_fd)
    os.close(sink_fd)
    return True


class _Capture:
    def __init__(self, stream: object, cap: int, *, tail: bool, on_overflow: threading.Event,
                 sink_fd: int | None = None):
        self._stream = stream
        self._cap = cap
        self._tail = tail
        self._overflow = on_overflow
        self._sink_fd = sink_fd
        self.data = bytearray()
        self.count = 0  # bytes kept (memory or file), never above the cap for non-tail
        self.thread = threading.Thread(target=self._run, daemon=True)
        self.thread.start()

    def _run(self) -> None:
        read = self._stream.read1  # type: ignore[attr-defined]
        while chunk := read(65536):
            if self._sink_fd is not None:
                keep = chunk[: max(0, self._cap - self.count)]
                view = memoryview(keep)
                while view:
                    view = view[os.write(self._sink_fd, view):]
                self.count += len(keep)
                if len(keep) < len(chunk):
                    self._overflow.set()
                continue
            self.data += chunk
            if len(self.data) > self._cap:
                if self._tail:
                    del self.data[: len(self.data) - self._cap]
                else:
                    del self.data[self._cap:]
                    self._overflow.set()
            self.count = len(self.data)
        self._stream.close()  # type: ignore[attr-defined]


def _feed(stream: object, data: bytes) -> None:
    try:
        stream.write(data)  # type: ignore[attr-defined]
    except BrokenPipeError:
        pass
    finally:
        try:
            stream.close()  # type: ignore[attr-defined]
        except BrokenPipeError:
            pass


_EFFECTIVE_PROPS = ("MemoryMax", "MemorySwapMax", "TasksMax", "CPUQuotaPerSecUSec",
                    "RuntimeMaxUSec", "NoNewPrivileges", "SystemCallArchitectures",
                    "SystemCallErrorNumber", "ControlGroup")
_CGROUP_FILES = ("memory.max", "memory.swap.max", "pids.max", "cpu.max")
_STATE_PROPS = ("LoadState", "ActiveState", "SubState", "Result", "ExecMainCode",
                "ExecMainStatus", "MemoryPeak")


def _expected_cgroup(unit: str) -> str:
    return f"{_manager_cgroup()}/{_SLICE}/{unit}"


def _cgroup_dir(group: str) -> Path:
    if not group.startswith("/user.slice/") or "/../" in group or not group.endswith(".service"):
        raise SandboxError("refusing an unidentified cgroup path")
    return Path(f"/sys/fs/cgroup{group}")


class _Unidentified(Exception):
    pass


def _fdinfo(path: str) -> tuple[str, str]:
    """(mnt_id, ino) of an open file. ``fdinfo`` needs only ptrace read access, which
    the account has over its own subordinate workloads; ``/proc/<pid>/fd`` would not."""
    fields = dict(line.split(":", 1) for line in Path(path).read_text().splitlines()
                  if ":" in line)
    return fields["mnt_id"].strip(), fields["ino"].strip()


def _credentials(pid: str) -> tuple[list[str], list[str]]:
    fields = dict(line.split(":", 1) for line in Path(f"/proc/{pid}/status").read_text()
                  .splitlines() if ":" in line)
    return fields["Uid"].split(), fields["Gid"].split()


def _identify(unit: str, expected: str, gate_fd: int, proc: "subprocess.Popen[bytes]",
              identity: WorkloadIdentity) -> tuple[int, dict[str, str]]:
    """Positively identify the held unit. Returns the held sandbox PID and effective limits.

    Every process in the unit's cgroup must carry exactly the recorded host UID
    and GID (real, effective, saved and filesystem)."""
    gate = _fdinfo(f"/proc/self/fdinfo/{gate_fd}")
    host_root = os.stat("/")
    want_uid, want_gid = [str(identity.host_uid)] * 4, [str(identity.host_gid)] * 4
    foreign = False
    end = time.monotonic() + _IDENTIFY_SECONDS
    while time.monotonic() < end:
        if proc.poll() is not None:
            raise _Unidentified("unit exited before it was identified")
        values = _show(unit, *_EFFECTIVE_PROPS, "MainPID")
        group = values.get("ControlGroup", "")
        if group:
            if group != expected:
                raise _Unidentified("unit is not in the expected cgroup")
            try:
                main_pid = int(values.get("MainPID", "0"))
                kernel = Path(f"/proc/{main_pid}/cgroup").read_text().strip()
                procs = (_cgroup_dir(expected) / "cgroup.procs").read_text().split()
                effective = {k: v for k, v in values.items() if k != "MainPID"}
                for name in _CGROUP_FILES:
                    effective[f"cgroup:{name}"] = (_cgroup_dir(expected) / name).read_text().strip()
            except (OSError, ValueError):
                time.sleep(_POLL_SECONDS)
                continue
            if main_pid <= 0 or kernel != f"0::{expected}":
                raise _Unidentified("kernel cgroup of the unit differs from systemd's")
            held_pid, foreign = None, False
            for pid in procs:
                try:
                    if _credentials(pid) != (want_uid, want_gid):
                        # e.g. nsenter before its setuid: not identified yet; keep polling
                        foreign = True
                        continue
                    if int(pid) == main_pid:
                        continue
                    held = _fdinfo(f"/proc/{pid}/fdinfo/{_GATE_FD}")
                    root = os.stat(f"/proc/{pid}/root")
                    wchan = Path(f"/proc/{pid}/wchan").read_text()
                except (OSError, KeyError):
                    continue  # exited or not yet set up; re-read on the next poll
                if (held == gate
                        and (root.st_dev, root.st_ino) != (host_root.st_dev, host_root.st_ino)
                        and "pipe" in wchan):
                    held_pid = int(pid)
            if held_pid is not None and not foreign:
                return held_pid, effective
        time.sleep(_POLL_SECONDS)
    raise _Unidentified("unit placement was not identified in time"
                        + ("; a unit process lacks the workload identity" if foreign else ""))


def _stop(unit: str) -> None:
    _systemctl("stop", unit, timeout=30)


def _cleanup(unit: str, cgroup: str, identified: bool) -> CleanupProof:
    state = _show(unit, "ActiveState").get("ActiveState", "")
    if state in ("active", "activating", "deactivating", "reloading"):
        _stop(unit)
    _systemctl("reset-failed", unit)
    path = _cgroup_dir(cgroup)
    end = time.monotonic() + _CLEANUP_SECONDS
    while True:
        unit_absent = _show(unit, "LoadState").get("LoadState") == "not-found"
        cgroup_absent = not path.exists()
        if (unit_absent and cgroup_absent) or time.monotonic() > end:
            return CleanupProof(unit, cgroup, identified, unit_absent, cgroup_absent)
        _systemctl("reset-failed", unit)
        time.sleep(0.1)


def _finished(state: Mapping[str, str]) -> bool:
    return (state.get("SubState") in ("exited", "failed", "dead")
            or state.get("ActiveState") in ("failed", "inactive"))


def _peak(state: Mapping[str, str]) -> int | None:
    value = state.get("MemoryPeak", "")
    if value.isdigit() and int(value) < 2**63:
        return int(value)
    return None


def run_bounded(spec: SandboxSpec, cancel: threading.Event | None = None,
                before_start: Callable[[Path], None] | None = None) -> RunResult:
    """Run ``spec`` in its own unit; always attempt exact cleanup before returning.

    ``before_start`` receives ``/proc/<pid>/root`` of the held sandbox (its own
    mount view) before the payload is released; raising from it aborts the run.
    """
    if not _KIND.fullmatch(spec.kind) or not spec.argv:
        raise SandboxError("invalid sandbox specification")
    if spec.identity != resolve_identity():
        raise SandboxError("workload identity differs from the deployment's")
    reason = sandbox_available()
    if reason is not None:
        raise SandboxError(f"sandbox unavailable: {reason}")
    unit = f"argus-{spec.kind}-{uuid.uuid4()}.service"
    if _show(unit, "LoadState").get("LoadState") != "not-found":
        raise SandboxError("unit name already in use")
    expected = _expected_cgroup(unit)
    control = Path(tempfile.mkdtemp(prefix="argus-run-",
                                    dir=session_environment()["XDG_RUNTIME_DIR"]))
    gate = control / "gate"
    os.mkfifo(gate, 0o600)
    held_fd = os.open(gate, os.O_RDWR | os.O_CLOEXEC)
    helper: _Helper | None = None
    try:
        try:
            if spec.identity.mode == "subordinate":
                helper = _Helper(spec)
            argv = _systemd_argv(spec, unit, gate, helper)
        except BaseException:
            os.close(held_fd)
            raise
        return _run(spec, unit, expected, held_fd, argv, cancel, before_start)  # owns held_fd
    finally:
        if helper is not None:
            helper.close()
        shutil.rmtree(control, ignore_errors=True)


def _run(spec: SandboxSpec, unit: str, expected: str, held_fd: int,
         argv: list[str], cancel: threading.Event | None,
         before_start: Callable[[Path], None] | None) -> RunResult:
    """Launch and supervise; closes ``held_fd`` exactly once on every path."""
    gate_fd: int | None = held_fd

    overflow = threading.Event()
    sink_fd = None
    try:
        if spec.stdout_file is not None:
            sink_fd = os.open(spec.stdout_file, os.O_WRONLY | os.O_CREAT | os.O_EXCL
                              | os.O_NOFOLLOW | os.O_CLOEXEC, 0o600)
        proc = subprocess.Popen(argv, stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                                stderr=subprocess.PIPE, env=session_environment(),
                                close_fds=True, start_new_session=True)
    except BaseException:
        os.close(held_fd)
        if sink_fd is not None:
            os.close(sink_fd)
        raise
    assert proc.stdin is not None and proc.stdout is not None and proc.stderr is not None
    out = _Capture(proc.stdout, spec.limits.max_stdout_bytes, tail=False, on_overflow=overflow,
                   sink_fd=sink_fd)
    err = _Capture(proc.stderr, spec.limits.max_stderr_bytes, tail=True, on_overflow=overflow)
    feeder = threading.Thread(target=_feed, args=(proc.stdin, spec.stdin), daemon=True)
    feeder.start()

    identified = False
    forced: Outcome | None = None
    state: dict[str, str] = {}
    try:
        try:
            sandbox_pid, effective = _identify(unit, expected, held_fd, proc, spec.identity)
        except _Unidentified as exc:
            cleanup = _cleanup(unit, expected, identified=False)
            raise PlacementError(f"{exc}; cleanup of {unit}: unit_absent={cleanup.unit_absent},"
                                 f" cgroup_absent={cleanup.cgroup_absent}") from None
        identified = True
        if before_start is not None:
            before_start(Path(f"/proc/{sandbox_pid}/root"))
        os.write(held_fd, b"1")
        gate_fd = None
        os.close(held_fd)

        backstop = time.monotonic() + spec.limits.runtime_seconds + _STOP_GRACE_SECONDS
        while True:
            state = _show(unit, *_STATE_PROPS)
            if _finished(state) or proc.poll() is not None:
                break
            if cancel is not None and cancel.is_set():
                forced = Outcome.CANCELLED
            elif overflow.is_set() and out.count >= spec.limits.max_stdout_bytes:
                forced = Outcome.OUTPUT_LIMIT
            elif time.monotonic() > backstop:
                forced = Outcome.TIMEOUT
            if forced is not None:
                break
            time.sleep(_POLL_SECONDS)
    except BaseException:
        if identified:
            _cleanup(unit, expected, identified=True)
        proc.kill()
        proc.wait()
        out.thread.join(timeout=10)
        _release_sink(out, sink_fd)
        raise
    finally:
        if gate_fd is not None:
            os.close(gate_fd)

    if forced is None and not _finished(state):
        # systemd-run exited between two state reads; a finished unit (failed units
        # persist until reset-failed) is read again rather than classified from stale state.
        end = time.monotonic() + _STOP_GRACE_SECONDS
        while not _finished(state) and time.monotonic() < end:
            time.sleep(_POLL_SECONDS)
            state = _show(unit, *_STATE_PROPS)
    cleanup = _cleanup(unit, expected, identified=True)
    try:
        proc.wait(timeout=_STOP_GRACE_SECONDS)
    except subprocess.TimeoutExpired:
        proc.kill()
        proc.wait()
    out.thread.join(timeout=10)
    err.thread.join(timeout=10)
    feeder.join(timeout=5)
    if not _release_sink(out, sink_fd):
        raise SandboxError("stdout capture did not finish; spool file left open")

    result = state.get("Result", "")
    exit_status: int | None = None
    if state.get("ExecMainStatus", "").isdigit():
        exit_status = int(state["ExecMainStatus"])
    if forced is None and overflow.is_set() and out.count >= spec.limits.max_stdout_bytes:
        forced = Outcome.OUTPUT_LIMIT  # truncated output is never a completed run
    if forced is not None:
        outcome = forced
    elif result == "timeout":
        outcome = Outcome.TIMEOUT
    elif result == "oom-kill":
        outcome = Outcome.OOM
    elif (result == "success" and state.get("SubState") == "exited"
          and state.get("ExecMainCode") == "1" and exit_status == 0):
        outcome = Outcome.COMPLETED
    else:
        outcome = Outcome.FAILED
    return RunResult(outcome, exit_status, result, bytes(out.data), bytes(err.data), unit,
                     effective, cleanup, _peak(state))
