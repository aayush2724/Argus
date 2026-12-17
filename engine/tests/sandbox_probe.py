"""Inert probe executed inside the sandbox. Prints one JSON report; never imports project code."""

import errno
import json
import os
import signal
import socket
import sys


def _status() -> dict[str, str]:
    fields = {}
    with open("/proc/self/status") as handle:
        for line in handle:
            key, _, value = line.partition(":")
            fields[key] = value.strip()
    return fields


def _read(path: str) -> str:
    with open(path) as handle:
        return handle.read()


def _write(path: str, size: int = 1) -> str:
    try:
        with open(path, "wb") as handle:
            handle.write(b"x" * size)
            handle.flush()
            os.fsync(handle.fileno())
        return "ok"
    except OSError as exc:
        return errno.errorcode.get(exc.errno or 0, str(exc.errno))


def _connect(port: int) -> str:
    sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    sock.settimeout(2)
    try:
        sock.connect(("127.0.0.1", port))
        return "connected"
    except OSError as exc:
        return errno.errorcode.get(exc.errno or 0, type(exc).__name__)
    finally:
        sock.close()


def _forks(count: int) -> dict[str, int]:
    children, failed = [], 0
    for _ in range(count):
        try:
            pid = os.fork()
        except OSError:
            failed += 1
            continue
        if pid == 0:
            signal.pause()
            os._exit(0)
        children.append(pid)
    for pid in children:
        os.kill(pid, 9)
        os.waitpid(pid, 0)
    return {"started": len(children), "failed": failed}


_SYSCALLS = {  # x86_64 numbers; each must be refused by the unit's seccomp deny-list
    "ptrace": 101, "swapon": 167, "reboot": 169, "init_module": 175, "clock_settime": 227,
    "keyctl": 250, "perf_event_open": 298, "userfaultfd": 323, "bpf": 321,
    "io_uring_setup": 425,
}


def _syscalls() -> dict[str, object]:
    import ctypes

    libc = ctypes.CDLL(None, use_errno=True)

    def call(number: int, *args: int) -> str:
        ctypes.set_errno(0)
        result = libc.syscall(number, *args)
        return "ok" if result >= 0 else errno.errorcode.get(ctypes.get_errno(), "?")

    report: dict[str, object] = {name: call(nr, 0, 0, 0, 0) for name, nr in _SYSCALLS.items()}
    report["unshare_user"] = call(272, 0x10000000)
    report["unshare_mount"] = call(272, 0x00020000)
    report["unshare_net"] = call(272, 0x40000000)
    report["seccomp"] = _status().get("Seccomp")
    fds = os.listdir("/proc/self/fd")
    report["inherited_fds"] = sorted(int(fd) for fd in fds if int(fd) > 2)[:-1]  # minus listdir's
    return report


def _attempt(action: object) -> str:
    try:
        action()  # type: ignore[operator]
        return "ok"
    except OSError as exc:
        return errno.errorcode.get(exc.errno or 0, type(exc).__name__)


def _escape(paths: dict[str, str]) -> dict[str, str]:
    """Try to write anywhere on the host from the ingestion sandbox (none is writable)."""
    def write(path: str) -> object:
        return lambda: _write_strict(path)

    return {
        "list_snapshots_root": _attempt(lambda: os.listdir(paths["snapshots_root"])),
        "read_sibling_manifest": _attempt(lambda: _read(paths["sibling_manifest"])),
        "write_sibling_snapshot": _attempt(write(paths["sibling_dir"] + "/planted")),
        "write_sibling_staging": _attempt(write(paths["sibling_staging"] + "/planted")),
        "write_source": _attempt(write(paths["source"] + "/planted")),
        "write_root": _attempt(write("/planted")),
        "write_out_parent": _attempt(write("/out/../planted")),
        "hardlink_source_into_out": _attempt(
            lambda: os.link(paths["source_file"], "/out/linked")),
        "write_out": _attempt(write("/out/allowed")),
        "write_scratch": _attempt(write("/tmp/allowed")),
    }


def _write_strict(path: str) -> None:
    with open(path, "xb") as handle:
        handle.write(b"x")


def main() -> None:
    mode = sys.argv[1]
    if mode == "report":
        status = _status()
        report = {
            "uid": os.getuid(), "gid": os.getgid(),
            "uid_map": _read("/proc/self/uid_map").split(),
            "no_new_privs": status.get("NoNewPrivs"),
            "cap_eff": status.get("CapEff"), "cap_bnd": status.get("CapBnd"),
            "seccomp": status.get("Seccomp"),
            "interfaces": sorted(name for _, name in socket.if_nameindex()),
            "host_loopback": _connect(int(os.environ["ARGUS_PROBE_PORT"])),
            "root_entries": sorted(os.listdir("/")),
            "env_keys": sorted(os.environ),
            "exists": {path: os.path.exists(path) for path in json.loads(os.environ["ARGUS_PROBE_PATHS"])},
            "write_root": _write("/argus-probe"),
            "write_ro_bind": _write("/snapshot/new-file"),
            "write_scratch_small": _write("/tmp/small", 1024),
            "write_scratch_over": _write("/tmp/large", 8 * 1024 * 1024),
            "snapshot": _read("/snapshot/inert.txt"),
        }
        print(json.dumps(report))
    elif mode == "syscalls":
        print(json.dumps(_syscalls()))
    elif mode == "escape":
        print(json.dumps(_escape(json.loads(os.environ["ARGUS_PROBE_PATHS"]))))
    elif mode == "lock":
        import fcntl
        import time

        fd = os.open("/out", os.O_RDONLY | os.O_DIRECTORY)
        fcntl.flock(fd, fcntl.LOCK_SH)
        _write_strict("/out/locked")
        time.sleep(float(sys.argv[2]))
    elif mode == "forks":
        print(json.dumps(_forks(int(sys.argv[2]))))
    elif mode == "memory":
        # Touch every page: lazily mapped zero pages are never charged to the cgroup.
        blob = bytearray(b"\x01") * (int(sys.argv[2]) * 1024 * 1024)
        print(len(blob))
    elif mode == "sleep":
        import time

        time.sleep(float(sys.argv[2]))
    elif mode == "exit":
        sys.stderr.write("probe failure diagnostic\n")
        raise SystemExit(int(sys.argv[2]))
    elif mode == "flood":
        stream = sys.stderr if sys.argv[2] == "stderr" else sys.stdout
        chunk = "y" * 65536
        for _ in range(int(sys.argv[3])):
            stream.write(chunk)
        stream.flush()


if __name__ == "__main__":
    main()
