#!/usr/bin/bash
set -euo pipefail
umask 077
test "$EUID" = 0
test "$(hostname -s)" = argus-benchmark
case "$(systemd-detect-virt --vm)" in qemu|kvm) ;; *) exit 1 ;; esac
test "$(ls /sys/class/net)" = lo
routes=$(ip -4 route show table main)
test -z "$routes"
routes=$(ip -6 route show table main)
test -z "$routes"
test -f /sys/fs/cgroup/cgroup.controllers

exec python3 -I -u - "${1:-recovery}" <<'PY'
from contextlib import contextmanager
import fcntl
import json
import os
from pathlib import Path
import re
import select
import subprocess
import sys
import time
import uuid

PHASE = sys.argv[1]
if PHASE not in {"recovery", "abrupt-cut", "abrupt-resume"}:
    raise SystemExit("Unknown ownership recovery mode")
MODE = "recovery" if PHASE == "recovery" else "abrupt"
ROOT = Path("/var/lib/argus-m0-ownership-probe" + ("-abrupt" if MODE == "abrupt" else ""))
CGROUP = Path("/sys/fs/cgroup/system.slice")
BOOT = Path("/proc/sys/kernel/random/boot_id").read_text().strip()
STATE = ROOT / "boot.json"
OWNED = []

ACTOR = """
import fcntl
from pathlib import Path
import subprocess
import sys

directory, role, generation = Path(sys.argv[1]), sys.argv[2], sys.argv[3]
if role == "stale":
    print("PAUSED", flush=True)
    if not sys.stdin.readline():
        sys.exit(2)
with (directory / "slot").open("a") as lock:
    try:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except BlockingIOError:
        sys.exit(73)
    current = directory / "generation"
    if role == "stale":
        if current.read_text() != generation:
            sys.exit(74)
        if sys.argv[4:]:
            subprocess.run(sys.argv[4:], check=True, timeout=10)
        (directory / "stale-admitted").touch()
        sys.exit(0)
    if generation:
        current.write_text(generation)
    if sys.argv[4:]:
        subprocess.run(sys.argv[4:], check=True, timeout=10)
    print("PAUSED", flush=True)
    sys.stdin.readline()
"""


def require(condition, message):
    if not condition:
        raise RuntimeError(message)


def run(*args):
    return subprocess.check_output(args, text=True, timeout=12).strip()


def property_of(unit, name):
    return run("systemctl", "show", "--property", name, "--value", unit)


def wait_for(predicate, description, seconds=8):
    deadline = time.monotonic() + seconds
    while not predicate():
        require(time.monotonic() < deadline, f"Timed out: {description}")
        time.sleep(0.05)


def unit_name():
    unit = f"argus-m0-recovery-{uuid.uuid4().hex}.service"
    OWNED.append(unit)
    return unit


def launch(unit, work=None, queued=False, lifetime=45):
    argv = [
        "systemd-run", "--quiet", "--unit", unit, "--service-type=exec",
        "-p", "KillMode=control-group", "-p", "TimeoutStopSec=4s",
        "-p", f"RuntimeMaxSec={lifetime}s", "-p", "MemoryMax=64M",
        "-p", "TasksMax=16", "-p", "CPUQuota=50%",
    ]
    if queued:
        argv += ["--no-block", "-p", "ExecStartPre=/usr/bin/sleep 60"]
    script = 'if [ "$1" != - ]; then : > "$1"; fi; /usr/bin/sleep 60 & wait'
    return [*argv, "/usr/bin/bash", "-c", script, "probe", str(work) if work else "-"]


def absent(unit):
    active = property_of(unit, "ActiveState")
    job = property_of(unit, "Job")
    events = CGROUP / unit / "cgroup.events"
    try:
        empty = "populated 0" in events.read_text().splitlines()
    except FileNotFoundError:
        empty = True
    return active in {"inactive", "failed"} and job in {"", "0"} and empty


def stop(unit):
    started = time.monotonic()
    if not absent(unit):
        run("systemctl", "stop", unit)
    require(absent(unit), f"Unproven teardown for {unit}")
    print(f"Absent {unit} after {time.monotonic() - started:.2f}s")


@contextmanager
def actor(directory, role, generation="", command=()):
    argv = [sys.executable, "-I", "-u", "-c", ACTOR, str(directory), role, generation, *command]
    with subprocess.Popen(argv, stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True) as child:
        try:
            require(select.select([child.stdout], [], [], 12)[0], f"No barrier for {role}")
            require(child.stdout.readline().strip() == "PAUSED", f"Unexpected barrier for {role}")
            yield child
        finally:
            if child.poll() is None:
                child.kill()
                child.wait(timeout=5)


def kill(child):
    child.kill()
    require(child.wait(timeout=5) == -9, "Expected controller SIGKILL")


def reject_stale(child, directory):
    child.stdin.write("resume\n")
    child.stdin.flush()
    require(child.wait(timeout=8) == 74, "Stale owner was not rejected")
    require(not (directory / "stale-admitted").exists(), "Stale mutation occurred")


def generation(directory, token):
    with (directory / "slot").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        (directory / "generation").write_text(token)


def certify_cleanup(directory, token, unit):
    with (directory / "slot").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        if (directory / "generation").read_text() != token:
            return False
        if (directory / "dispatch-pending").exists() or not absent(unit):
            return False
        (directory / "cleanup-certified").write_text(token)
        return True


def test_unacknowledged_start():
    for delivered in (False, True):
        label = "queued" if delivered else "not-yet-visible"
        directory = ROOT / label
        directory.mkdir()
        unit = unit_name()
        marker = directory / "work-started"
        pending = directory / "dispatch-pending"
        command = launch(unit, marker, queued=True)
        pending.touch()
        with actor(directory, "owner", "1") as owner:
            if delivered:
                # Trusted dispatch gets the queue acknowledgement. The owner gets no reply.
                run(*command)
                wait_for(lambda: property_of(unit, "ActiveState") == "activating", "unacknowledged launch")
            else:
                require(absent(unit), "Expected no visible unit before dispatch")
            with actor(directory, "stale", "1", command) as stale:
                kill(owner)
                generation(directory, "2")
                require(not certify_cleanup(directory, "2", unit), "Certified pending dispatch")
                require(not (directory / "cleanup-certified").exists(), "Admitted work with a pending request")
                reject_stale(stale, directory)
                stop(unit)
                pending.unlink()
                require(certify_cleanup(directory, "2", unit), "Reconciled slot stayed blocked")
                require(absent(unit) and not marker.exists(), "Revoked unit executed workload")
                replacement = unit_name()
                run(*launch(replacement))
                stop(replacement)
        print(f"PASS unacknowledged start quarantined and fenced {label}")


def test_faults():
    for label, registered in (("before-registration", ""), ("after-registration", "1"),
                              ("queued-launch", "1")):
        directory = ROOT / label
        directory.mkdir()
        unit = unit_name()
        marker = directory / "work-started"
        command = launch(unit, marker, queued=True) if label == "queued-launch" else ()
        with actor(directory, "owner", registered, command) as owner:
            if command:
                wait_for(lambda: property_of(unit, "ActiveState") == "activating", "queued launch")
            with actor(directory, "stale", "1") as stale:
                kill(owner)
                generation(directory, "2")
                stop(unit)
                reject_stale(stale, directory)
                require(absent(unit) and not marker.exists(), f"Late work after {label}")
        print(f"PASS crash and late-start fence {label}")

    for phase in ("before-stop", "after-stop"):
        directory = ROOT / phase
        directory.mkdir()
        unit = unit_name()
        run(*launch(unit))
        cleanup_command = ("systemctl", "stop", unit) if phase == "after-stop" else ()
        with actor(directory, "cleanup", "1", cleanup_command) as cleaner:
            if phase == "after-stop":
                require(absent(unit), "Cleaner returned before runtime was absent")
            with actor(directory, "stale", "1") as stale:
                kill(cleaner)
                generation(directory, "2")
                if phase == "before-stop":
                    require(not certify_cleanup(directory, "2", unit), "Certified cleanup with live runtime")
                    require(not (directory / "cleanup-certified").exists(), "Slot released without proof")
                    print("PASS live runtime blocks cleanup completion")
                stop(unit)
                require(not certify_cleanup(directory, "1", unit), "Old cleanup token certified completion")
                require(certify_cleanup(directory, "2", unit), "Replacement could not certify cleanup")
                reject_stale(stale, directory)
        print(f"PASS cleanup takeover {phase}")

    unit = unit_name()
    run(*launch(unit, lifetime=3))
    wait_for(lambda: property_of(unit, "Result") == "timeout" and absent(unit), "watchdog teardown")
    print("PASS watchdog expired and removed runtime")


def stage_reboot():
    unit = unit_name()
    run(*launch(unit, lifetime=90))
    require(not absent(unit), "Missing reboot witness")
    with STATE.open("x") as record:
        json.dump({"boot": BOOT, "unit": unit, "mode": MODE}, record)
        record.flush()
        os.fsync(record.fileno())
    for path in (ROOT, ROOT.parent):
        directory = os.open(path, os.O_DIRECTORY)
        try:
            os.fsync(directory)
        finally:
            os.close(directory)
    print(f"Reboot witness {unit} on {BOOT}")
    return unit


def verify_reboot():
    old = json.loads(STATE.read_text())
    require(re.fullmatch(r"argus-m0-recovery-[0-9a-f]{32}\.service", old["unit"]), "Invalid saved unit")
    require(old["mode"] == MODE, "Saved run mode mismatch")
    require(old["boot"] != BOOT, "Boot ID unchanged. Reboot the guest first.")
    require(absent(old["unit"]), "Old runtime survived reboot")
    directory = ROOT / "restart"
    directory.mkdir()
    generation(directory, "2")
    with actor(directory, "stale", "1") as stale:
        reject_stale(stale, directory)
    unit = unit_name()
    run(*launch(unit))
    stop(unit)
    label = "abrupt restart" if MODE == "abrupt" else "reboot"
    print(f"PASS {label} reconciliation {old['boot']} -> {BOOT}")


witness = None
if PHASE == "abrupt-cut":
    require(not ROOT.exists(), "Abrupt-cut phase requires a fresh overlay")
elif PHASE == "abrupt-resume":
    require(STATE.is_file(), "Abrupt-resume phase requires a saved cut witness")
try:
    if ROOT.exists():
        verify_reboot()
    else:
        ROOT.mkdir(mode=0o700)
        if MODE == "abrupt":
            test_unacknowledged_start()
        else:
            test_faults()
        witness = stage_reboot()
finally:
    for unit in reversed(OWNED):
        if unit != witness:
            stop(unit)

if witness:
    try:
        require(not absent(witness), "Reboot witness exited before reboot request")
        if MODE == "abrupt":
            print("ARGUS_M0_OWNERSHIP_ABRUPT_READY")
        else:
            print("ARGUS_M0_OWNERSHIP_REBOOT_READY")
            run("systemctl", "--no-block", "reboot")
            print("ARGUS_M0_OWNERSHIP_REBOOT_REQUESTED")
    except Exception:
        stop(witness)
        raise
else:
    print("ARGUS_M0_OWNERSHIP_ABRUPT_PROBE_OK" if MODE == "abrupt"
          else "ARGUS_M0_OWNERSHIP_RECOVERY_PROBE_OK")
PY
