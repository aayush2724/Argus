#!/usr/bin/env python3
"""Run a separately identified compatibility smoke against the pinned task."""

import argparse
from contextlib import contextmanager
from hashlib import sha256
import http.client
from http.server import ThreadingHTTPServer
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import threading
import types
from urllib.parse import urlsplit
from unittest.mock import patch

from fixture_analyzer import Handler

PIN = "b8d95b7720491b21d039b7504999577ba7ebb12b"
TASK_SHA256 = "a283ab388eb855d729d5178e01bf6209aa6457f42f90fe19ed716b442c661ce2"


class Celery:
    def __init__(self, *_args):
        pass

    def config_from_object(self, _config):
        pass

    def task(self, **_kwargs):
        return lambda function: function


def load_task(checkout, utils):
    env = {"PATH": "/usr/bin:/bin", "GIT_CONFIG_NOSYSTEM": "1", "GIT_CONFIG_GLOBAL": "/dev/null",
           "GIT_NO_REPLACE_OBJECTS": "1", "GIT_TERMINAL_PROMPT": "0"}
    git = ["/usr/bin/git", "-C", str(checkout)]
    pin = subprocess.check_output([*git, "rev-parse", "HEAD"], env=env, text=True, timeout=5).strip()
    if pin != PIN:
        raise ValueError(f"Expected upstream revision {PIN}")
    source = subprocess.check_output([*git, "show", f"{pin}:evaluation/tasks.py"], env=env, timeout=5)
    if sha256(source).hexdigest() != TASK_SHA256:
        raise ValueError("Pinned task checksum mismatch")
    task = types.ModuleType("sastbench_tasks_probe")
    celery = types.ModuleType("celery")
    celery.Celery = Celery
    with patch.dict(sys.modules, {"celery": celery, "utils": utils}):
        exec(compile(source, "pinned-sastbench/evaluation/tasks.py", "exec"), vars(task))
    return task


@contextmanager
def endpoint(handler=Handler):
    with ThreadingHTTPServer(("127.0.0.1", 0), handler) as server:
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        try:
            yield f"http://127.0.0.1:{server.server_port}"
        finally:
            server.shutdown()
            thread.join(timeout=2)
            if thread.is_alive():
                raise RuntimeError("Fixture listener did not stop")


def request(base, url, payload=None):
    parsed = urlsplit(url)
    allowed = {"/health"} if payload is None else {"/preprocess", "/analyze"}
    if url != base + parsed.path or parsed.path not in allowed:
        raise ValueError("Unexpected evaluator endpoint")
    body = json.dumps(payload) if payload is not None else None
    connection = http.client.HTTPConnection("127.0.0.1", urlsplit(base).port, timeout=2)
    try:
        connection.request("GET" if body is None else "POST", parsed.path, body)
        result = connection.getresponse()
        return result.status, json.loads(result.read(65537))
    finally:
        connection.close()


class UnhealthyHandler(Handler):
    def do_GET(self):
        self.respond(503, {"status": "error"})


def run_case(module, utils, base, unhealthy=False, credential=False):
    findings = [
        {"finding_id": "a", "ground_truth": "true_positive", "to_analyzer": {"mode": "true_positive"}},
        {"finding_id": "b", "ground_truth": "false_positive", "to_analyzer": {"mode": "true_positive"}},
        {"finding_id": "c", "ground_truth": "false_positive", "to_analyzer": {"mode": "error"}},
    ]
    calls = []
    stopped = []
    with tempfile.TemporaryDirectory(prefix="argus-sastbench-compat-") as tmp:
        root = Path(tmp)
        snapshot, output = root / "snapshot", root / "output"
        snapshot.mkdir()
        output.mkdir()
        (snapshot / "source.txt").write_text("synthetic source\n")
        (root / "labels.json").write_text("synthetic scorer-only label\n")
        (root / "history.txt").write_text("synthetic evaluator-only history\n")

        def start(_agent, *, volumes, environment, internal_port):
            if (volumes != {str(snapshot): "/workspace", str(output): "/output"}
                    or environment != {"PYTHONUNBUFFERED": "1"} or internal_port != 8000):
                raise ValueError("Unexpected mount, credential or endpoint request")
            assert sorted(p.name for p in snapshot.iterdir()) == ["source.txt"]
            return {"base_url": base, "project_name": "compat-fixture", "container_id": "compat-fixture"}

        def post(url, payload, timeout_seconds):
            assert timeout_seconds == 2
            calls.append((urlsplit(url).path, payload))
            status, data = request(base, url, payload)
            if status != 200:
                raise RuntimeError(f"Fixture HTTP status {status}")
            return data

        replacements = {
            "setup_git_worktree": lambda *_: snapshot,
            "get_processed_data_id": lambda *_: "fixture",
            "start_rest_container": start,
            "wait_for_http": lambda url, **_: request(base, url)[0] == 200,
            "post_json": post,
            "get_processed_data_cache_dir": lambda: root / "cache",
            "stop_rest_container": lambda _path, project, cid: stopped.append((project, cid)),
            "get_rest_container_logs": lambda _id: "inert fixture error",
        }
        synthetic_environment = {"OPENAI_API_KEY": "synthetic-fixture-canary"} if credential else {}
        with (
            patch.multiple(utils, create=True, **replacements),
            patch.object(module, "tempfile", types.SimpleNamespace(
                mkdtemp=lambda **_: str(output), gettempdir=tempfile.gettempdir)),
            patch.dict(os.environ, synthetic_environment, clear=True),
        ):
            task = types.SimpleNamespace(update_state=lambda **_: None)
            result = module.process_commit(task, "fixture-repo", PIN, findings, str(root),
                                           preprocessing_timeout=2, analysis_timeout=2)
        if credential:
            assert result["status"] == "error"
            assert result["error"] == "Unexpected mount, credential or endpoint request"
            assert not calls and not stopped
            return
        if unhealthy:
            assert result["status"] == "error" and not calls, result
            assert not stopped, "Stock task cleanup behavior changed"
            return
        assert result["status"] == "success", result
        assert calls == [
            ("/preprocess", {"repo_path": "/workspace", "output_path": "/output", "commit_hash": PIN}),
            *(("/analyze", {"processed_data_path": "/output", "finding_data": finding["to_analyzer"]})
              for finding in findings),
        ], calls
        assert stopped == [("compat-fixture", "compat-fixture")]
        assert [item["status"] for item in result["results"]] == ["success", "success", "error"]
        assert [item["is_correct"] for item in result["results"][:2]] == [True, False]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("checkout", type=Path)
    args = parser.parse_args()
    if not __debug__:
        raise RuntimeError("Compatibility smoke requires assertions enabled")
    utils = types.ModuleType("utils")
    task = load_task(args.checkout, utils)
    with endpoint() as control:
        for unhealthy, credential in ((False, False), (True, False), (False, True)):
            with endpoint(UnhealthyHandler if unhealthy else Handler) as target:
                run_case(task, utils, target, unhealthy, credential)
            try:
                request(target, target + "/health")
            except ConnectionRefusedError:
                pass
            else:
                raise RuntimeError("Owned fixture listener survived")
            assert request(control, control + "/health")[0] == 200
    print("ARGUS_SASTBENCH_INERT_COMPATIBILITY_OK")
    print("Pinned task, inert HTTP analyzer, synthetic inputs and scorer parity. No Docker or official CLI.")


if __name__ == "__main__":
    main()
