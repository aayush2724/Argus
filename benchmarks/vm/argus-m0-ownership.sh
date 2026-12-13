#!/usr/bin/bash
set -euo pipefail
umask 077
test "$EUID" = 0
test "$(hostname -s)" = argus-benchmark
case "$(systemd-detect-virt --vm)" in qemu|kvm) ;; *) exit 1 ;; esac
test "$(ls /sys/class/net)" = lo
test -z "$(ip -4 route show table main)"
test -z "$(ip -6 route show table main)"
test -f /sys/fs/cgroup/cgroup.controllers

exec python3 -I -u - <<'PY'
import fcntl
from pathlib import Path
import select
import subprocess
import sys
import tempfile
import time

CONTROLLER = """
import fcntl
from pathlib import Path
import subprocess
import sys

directory, mode = Path(sys.argv[1]), sys.argv[2]
epoch = directory / "epoch"
unit = directory.name + ".service"
if mode == "delayed":
    print("BEFORE_START", flush=True)
    if sys.stdin.readline() != "resume\\n":
        sys.exit(2)
with (directory / "slot").open("a") as lock:
    try:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except BlockingIOError:
        sys.exit(73)
    if mode == "delayed" and epoch.read_text() != "1":
        sys.exit(74)
    if mode == "owner":
        epoch.write_text("1")
        print("REGISTERED", flush=True)
        if sys.stdin.readline() != "start\\n":
            sys.exit(2)
    subprocess.run([
        "systemd-run", "--quiet", "--unit", unit, "--service-type=exec",
        "-p", "KillMode=control-group", "-p", "RuntimeMaxSec=90s",
        "-p", "TimeoutStopSec=5s", "-p", "TasksMax=16",
        "-p", "MemoryMax=64M", "-p", "CPUQuota=50%",
        "/usr/bin/bash", "-c", "/usr/bin/sleep 60 & wait",
    ], check=True, timeout=10)
    print("STARTED", flush=True)
    sys.stdin.readline()
"""


def systemctl(*args):
    return subprocess.check_output(["systemctl", *args], text=True, timeout=10).strip()


def expect_event(controller, expected):
    if not select.select([controller.stdout], [], [], 15)[0]:
        raise RuntimeError(f"Timed out waiting for {expected}")
    observed = controller.stdout.readline().strip()
    if observed != expected:
        raise RuntimeError(f"Expected {expected}, got {observed!r}")


with tempfile.TemporaryDirectory(prefix="argus-ownership-", dir="/run") as tmp:
    directory = Path(tmp)
    unit = directory.name + ".service"
    cmd = [sys.executable, "-I", "-u", "-c", CONTROLLER, tmp]
    print(f"Boot {(Path('/proc/sys/kernel/random/boot_id').read_text().strip())}; unit {unit}")
    owner = subprocess.Popen(cmd + ["owner"], stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True)
    delayed = None
    try:
        expect_event(owner, "REGISTERED")
        contender = subprocess.run(cmd + ["contender"], input="", text=True, timeout=15)
        if contender.returncode != 73:
            raise RuntimeError(f"Contender exit status {contender.returncode}, expected 73")
        print("PASS controller exclusivity after registration")

        delayed = subprocess.Popen(cmd + ["delayed"], stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True)
        expect_event(delayed, "BEFORE_START")
        owner.stdin.write("start\n")
        owner.stdin.flush()
        expect_event(owner, "STARTED")
        owner.kill()
        if owner.wait(timeout=5) != -9:
            raise RuntimeError("Expected controller SIGKILL")
        print("PASS injected controller crash after runtime startup")

        with (directory / "slot").open("a") as replacement_lock:
            fcntl.flock(replacement_lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
            # Revoke before stopping. A delayed launcher must recheck under this lock.
            (directory / "epoch").write_text("2")
            group = systemctl("show", "--property=ControlGroup", "--value", unit)
            if not group.startswith("/") or not group.endswith("/" + unit):
                raise RuntimeError(f"Cannot recover exact cgroup for {unit}: {group!r}")
            cgroup = Path("/sys/fs/cgroup" + group)
            events = cgroup / "cgroup.events"
            deadline = time.monotonic() + 5
            while len((cgroup / "cgroup.procs").read_text().splitlines()) < 2:
                if time.monotonic() >= deadline:
                    raise RuntimeError(f"Missing runtime parent or child in {group}")
                time.sleep(0.05)
            if "populated 1" not in events.read_text().splitlines():
                raise RuntimeError(f"Crash did not leave a live runtime in {group}")
            print(f"Recovered live runtime {group}")
            systemctl("stop", unit)
            if events.exists() and "populated 0" not in events.read_text().splitlines():
                raise RuntimeError(f"Tasks remain in {group}")
            print("PASS replacement stopped independently discovered runtime")

        delayed.stdin.write("resume\n")
        delayed.stdin.flush()
        if delayed.wait(timeout=15) != 74:
            raise RuntimeError("Delayed controller did not reject its stale epoch")
        if systemctl("show", "--property=ActiveState", "--value", unit) != "inactive":
            raise RuntimeError(f"Runtime active after releasing stale controller: {unit}")
        print("PASS late start rejected after cleanup")
    finally:
        for controller in (owner, delayed):
            if controller is not None and controller.poll() is None:
                controller.kill()
                controller.wait(timeout=5)
        if systemctl("show", "--property=LoadState", "--value", unit) != "not-found":
            systemctl("stop", unit)

print("ARGUS_M0_OWNERSHIP_PROBE_OK")
PY
