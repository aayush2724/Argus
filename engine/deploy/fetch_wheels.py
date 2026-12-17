"""Fetch the exact wheels uv.lock pins for the deployment interpreter (stdlib only).

Usage: python3 -I fetch_wheels.py UV_LOCK REQUIREMENTS OUT_DIR

Runs unprivileged on the build host. For every requirement line exported from
the lock (``name==version`` with ``--hash=sha256:`` options) it selects the
single best wheel compatible with CPython 3.14 on glibc x86-64, downloads it
over HTTPS from the URL in uv.lock and keeps it only if its SHA-256 equals both
the lock's hash and one of the requirement's hashes. No source distribution is
ever fetched or built. Any mismatch, missing wheel or non-HTTPS URL is fatal.
"""

import hashlib
import re
import sys
import tomllib
import urllib.request
from pathlib import Path

PY = (3, 14)
GLIBC = (2, 44)  # newest manylinux glibc requirement accepted: the host's glibc
_REQ = re.compile(r"^([A-Za-z0-9._-]+)==([^ ;\\]+)")


def _norm(name: str) -> str:
    return re.sub(r"[-_.]+", "-", name).lower()


def _rank(filename: str) -> int | None:
    """Lower is better; None if incompatible."""
    stem = filename[:-4]
    parts = stem.split("-")
    py_tags, abi_tags, plat_tags = (set(p.split(".")) for p in parts[-3:])
    plat_ok = "any" in plat_tags or "linux_x86_64" in plat_tags or any(
        (m := re.fullmatch(r"manylinux_(\d+)_(\d+)_x86_64", t))
        and (int(m[1]), int(m[2])) <= GLIBC for t in plat_tags) or bool(
        plat_tags & {"manylinux1_x86_64", "manylinux2010_x86_64", "manylinux2014_x86_64"})
    if not plat_ok:
        return None
    cp = f"cp{PY[0]}{PY[1]}"
    if cp in py_tags and cp in abi_tags:
        return 0
    if "abi3" in abi_tags and any(re.fullmatch(r"cp3(\d+)", t) and int(t[3:]) <= PY[1]
                                  for t in py_tags):
        return 1
    if "none" in abi_tags and py_tags & {"py3", f"py{PY[0]}{PY[1]}", cp}:
        return 2
    return None


def main(lock_path: str, requirements: str, out: str) -> int:
    lock = {(_norm(p["name"]), p["version"]): p
            for p in tomllib.loads(Path(lock_path).read_text())["package"]}
    out_dir = Path(out)
    out_dir.mkdir(mode=0o755)
    text = Path(requirements).read_text().replace("\\\n", " ")
    for line in text.splitlines():
        if not line.strip() or line.lstrip().startswith("#"):
            continue
        if "sys_platform == 'win32'" in line:
            continue  # not installed on Linux
        match = _REQ.match(line.strip())
        if match is None:
            raise SystemExit(f"unrecognized requirement: {line[:80]}")
        name, version = _norm(match[1]), match[2]
        wanted = set(re.findall(r"--hash=sha256:([0-9a-f]{64})", line))
        package = lock.get((name, version))
        if package is None or not wanted:
            raise SystemExit(f"{name}=={version}: not pinned with hashes in the lock")
        candidates = sorted(
            (rank, wheel["url"].rsplit("/", 1)[1], wheel) for wheel in package.get("wheels", [])
            if (rank := _rank(wheel["url"].rsplit("/", 1)[1])) is not None)
        if not candidates:
            raise SystemExit(f"{name}=={version}: no compatible wheel (source builds refused)")
        _rank_value, filename, wheel = candidates[0]
        expected = wheel["hash"].removeprefix("sha256:")
        if not wheel["url"].startswith("https://") or expected not in wanted:
            raise SystemExit(f"{name}=={version}: wheel URL or hash not consistent with lock")
        with urllib.request.urlopen(wheel["url"], timeout=60) as response:
            data = response.read()
        if hashlib.sha256(data).hexdigest() != expected:
            raise SystemExit(f"{filename}: SHA-256 differs from uv.lock")
        (out_dir / filename).write_bytes(data)
        print(f"{expected}  {filename}")
    return 0


if __name__ == "__main__":
    if len(sys.argv) != 4:
        raise SystemExit(__doc__)
    raise SystemExit(main(*sys.argv[1:]))
