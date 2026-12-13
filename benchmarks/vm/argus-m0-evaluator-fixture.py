"""Exercise the inert evaluator HTTP boundary inside a guest-only namespace."""

import http.client
import io
import json
import os
from pathlib import Path
import runpy
import signal
import subprocess
import sys
import threading
import time

from http.server import ThreadingHTTPServer


fixture, directory = map(Path, sys.argv[1:])
handler = runpy.run_path(str(fixture))["Handler"]
sample = {
    "ground_truth": (directory / "labels.json").read_text().strip(),
    "history": (directory / ".git" / "HEAD").read_text().strip(),
    "to_analyzer": {"finding_data": {"mode": "true_positive"}},
}
if "ARGUS_FAKE_CREDENTIAL" in os.environ:
    raise RuntimeError("Evaluator inherited fake credential variable")
try:
    (directory.parent / "credentials" / "token").read_text()
except (FileNotFoundError, PermissionError):
    pass
else:
    raise RuntimeError("Evaluator could read the private credential canary")
if {entry.name for entry in Path("/sys/class/net").iterdir()} != {"lo"}:
    raise RuntimeError("Evaluator has an unexpected network interface")
for version in ("-4", "-6"):
    routes = subprocess.check_output(["/usr/sbin/ip", version, "route", "show", "table", "main"],
                                     text=True, timeout=2)
    if routes.strip():
        raise RuntimeError("Evaluator has an unexpected route")


class CheckedHandler(handler):
    def do_POST(self):
        size = int(self.headers.get("Content-Length", "0"))
        if not 0 < size <= 1024:
            self.respond(400, {})
            return
        body = self.rfile.read(size)
        expected = {"/preprocess": {"repo": "synthetic"}, "/analyze": sample["to_analyzer"]}
        if self.path not in expected or json.loads(body) != expected[self.path]:
            self.respond(400, {})
            return
        self.rfile = io.BytesIO(body)
        super().do_POST()


def request(method, path, body=None):
    client = http.client.HTTPConnection("127.0.0.1", 8000, timeout=2)
    try:
        client.request(method, path, json.dumps(body) if body is not None else None)
        response = client.getresponse()
        return response.status, json.loads(response.read())
    finally:
        client.close()


with ThreadingHTTPServer(("127.0.0.1", 8000), CheckedHandler) as server:
    threading.Thread(target=server.serve_forever, daemon=True).start()
    if request("GET", "/health") != (200, {"status": "ok"}):
        raise RuntimeError("Evaluator could not reach its loopback fixture")
    if request("POST", "/preprocess", {"repo": "synthetic"})[0] != 200:
        raise RuntimeError("Fixture preprocess failed")
    status, payload = request("POST", "/analyze", sample["to_analyzer"])
    if status != 200 or payload.get("prediction") != sample["ground_truth"]:
        raise RuntimeError("Fixture scoring path failed")
    if request("POST", "/analyze", sample)[0] != 400:
        raise RuntimeError("Analyzer accepted labels or history")
    (directory / "ready").touch()
    while not (directory / "interrupt").exists():
        time.sleep(0.1)
    os.kill(os.getpid(), signal.SIGKILL)
