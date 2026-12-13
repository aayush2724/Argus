"""Cut power to an inert disposable guest when its serial witness is ready."""

import json
from pathlib import Path
import socket
import sys
import time


def quit_guest(stream):
    if "QMP" not in json.loads(stream.readline()):
        raise RuntimeError("Missing QMP greeting")
    for command in ("qmp_capabilities", "quit"):
        stream.write(json.dumps({"execute": command}).encode() + b"\n")
        while True:
            reply = json.loads(stream.readline())
            if "event" not in reply:
                if "return" not in reply:
                    raise RuntimeError(f"QMP rejected {command}: {reply}")
                break


def main():
    serial, monitor = map(Path, sys.argv[1:])
    deadline = time.monotonic() + 360
    marker = b"ARGUS_M0_OWNERSHIP_ABRUPT_READY"
    with serial.open("rb") as log:
        partial = b""
        while time.monotonic() < deadline:
            partial += log.read(65536)
            lines = partial.split(b"\n")
            partial = lines.pop()
            if marker + b"\r" in lines or marker in lines:
                break
            if len(partial) > 65536:
                raise RuntimeError("Oversized serial line before abrupt-cut witness")
            time.sleep(0.1)
        else:
            raise TimeoutError("No abrupt-cut witness in the serial log")
    with socket.socket(socket.AF_UNIX) as client:
        client.settimeout(5)
        client.connect(str(monitor))
        with client.makefile("rwb", buffering=0) as stream:
            quit_guest(stream)
    print("ARGUS_M0_HOST_QMP_QUIT_OK")


if __name__ == "__main__":
    main()
