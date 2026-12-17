"""Pinned Semgrep scanner artifact: ``semgrep-core`` and its bundled libraries.

Source: the reviewed Semgrep 1.189.0 linux/amd64 wheel (docs/DEPENDENCIES.md).
Only the native engine and its bundled shared libraries are extracted; the
Python CLI and its dependency set are never installed or executed. The
extracted ``semgrep-core`` matches the binary that passed the M0 offline canary.

Operator installation (outside Git, e.g. ``~/.local/share/argus/scanner``)::

    uv run --locked --no-sync python -m argus.scanner.artifact install WHEEL DEST

Every scan re-verifies every file hash and rejects extra, missing or linked
entries before the artifact is mounted read-only.
"""

import hashlib
import json
import os
import stat
import sys
import zipfile
from dataclasses import dataclass
from pathlib import Path

SEMGREP_VERSION = "1.189.0"
WHEEL_NAME = ("semgrep-1.189.0-cp310.cp311.cp312.cp313.cp314.cp315.py310.py311.py312.py313."
              "py314.py315-none-manylinux_2_34_x86_64.whl")
WHEEL_URL = ("https://files.pythonhosted.org/packages/0b/79/"
             "02f1fcff3b474a5f46d3502f51c894bf4f1d99e401061474b0bf4cb723f0/" + WHEEL_NAME)
WHEEL_SHA256 = "9e811f0c93b0ca03a3c7400aa9ba9626ff665ca077172070a0d0f97c45f88739"
_MEMBER_PREFIX = "semgrep-1.189.0.data/purelib/semgrep/bin/"

ARTIFACT_FILES: dict[str, str] = {
    "semgrep-core": "08a0973339b67602aed31286d78b44106b5c55b882fc670c9af455aac1e6ee8b",
    "libs/libbz2.so.1": "bfbfcdf5306531d7b2a0167ce92a31d9aeac2c433376df9036e97e82852cbf70",
    "libs/libcom_err.so.2": "380eaefae7b198294c6b0873476036e1834cb9abd3a56cea9648b36f06f53258",
    "libs/libcrypto.so.3": "5f5b2f6cd18b4608a62c1bf4ef94c7de516b190ccb06dc2bf212ad2b9f8d5aef",
    "libs/libcurl.so.4": "ce86504a9f384b57404c5f64915d8b022e7fafdc7eb6e14874a98f59ab878683",
    "libs/libdw.so.1": "dcadbf5f305b865ca20769890a1581e0f003e5a9932a5d749f289172e21f04fa",
    "libs/libelf.so.1": "c1de3f4c32fbce0c5f2a074885051331db83defbb45b67129885ea414343b3b9",
    "libs/libev.so.4": "45d8ade6463eb2cf75810e01f86df23745dea47398d202c3e2d16e1948ef85cd",
    "libs/libgcc_s.so.1": "6c34345941f845e3148b4f789548b602cf62fa9545c220bd3f1fdd39c3fcf72f",
    "libs/libgmp.so.10": "a7154a5e29bc3ac9c1799996635cbb86fb75ba4f02cb08ce01457bc6c3957937",
    "libs/libgssapi_krb5.so.2": "2a24a70fc494738e4ef5a19da46d7a7345069dfc374e2f29098bac8a0b0435ea",
    "libs/libk5crypto.so.3": "eefc52f3a56e9812d06593a667a19e73ac6a8410c55488e55dd4b48379aab581",
    "libs/libkeyutils.so.1": "338049f8e2686318fdeb35ed5eaa6f4609d3712bb6e25b4bd4af72ab3fcc9f89",
    "libs/libkrb5.so.3": "15372c7a70953490518ff3d3993e3ce1178f9ce9f0870eeab3aa7028ac4cf5a7",
    "libs/libkrb5support.so.0": "bc1a190f895368766ae128f93408035beaf79e19f579a58fefd2b76231c82660",
    "libs/liblzma.so.5": "318727e0ec8349431d45d5ab9120bb680fdec80c4f64fcf598a3e844cbf75cec",
    "libs/libm.so.6": "736f9f29b109eb1c15d7ea1d3db6f174c1c274770498032042e3e10b4f374779",
    "libs/libnghttp2.so.14": "b3559ee69b958e019f979363ce328e25c0de45a2ecece422e4578b4c36ee2238",
    "libs/libpcre2-8.so.0": "52c60cabd23b6fcbb96666c101445938cbb372ff14a8338f635df81d97857ba1",
    "libs/libresolv.so.2": "2880dd9a0764fcb13bdcae4572d2b6ddca191612227edac154838a7430fcaa6b",
    "libs/libselinux.so.1": "4c44094ec2e733514fed7a14eb35ee17b6007967f04877ffd87fc880e61017d1",
    "libs/libssl.so.3": "6d37a29022e8e7736fdb5d8592a526a09f839fc1121a1b8c9ba84abf8c0418be",
    "libs/libstdc++.so.6": "952d5efc9d97cff05bde7edc48e5aadee0c40dd003a21f800938a3b62927cb7c",
    "libs/libtree-sitter.so.0.26": "a644bdc6e8d268dfecfa390944649f241d14c3a75f13e219652cae5195eef8cb",
    "libs/libunwind.so.8": "5c82cb252136b475bcb68f78ff61575538a36a43161b276df8a774f1899c4596",
    "libs/libz.so.1": "18fed02c1fd62a46482150b38fb2ca93cd36d17c7a660dd79c8012251a5d941c",
    "libs/libzstd.so.1": "75b4f41a07135b9ab5e94ee660f8efddd8037f7350e7c952a04c06d26f2a29dc",
}
_DIRS = {"libs"}


class ArtifactError(Exception):
    """The scanner artifact is missing, altered or unsafe; scanning must not start."""


@dataclass(frozen=True)
class ArtifactIdentity:
    version: str
    wheel_sha256: str
    files_digest: str


def files_digest() -> str:
    canonical = json.dumps(ARTIFACT_FILES, sort_keys=True, separators=(",", ":")).encode()
    return "sha256:" + hashlib.sha256(b"argus.scanner-artifact.v1\0" + canonical).hexdigest()


def _hash_file(path: Path) -> str:
    digest = hashlib.sha256()
    fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_CLOEXEC)
    with os.fdopen(fd, "rb") as handle:
        if not stat.S_ISREG(os.fstat(handle.fileno()).st_mode):
            raise ArtifactError("artifact entry is not a regular file")
        while chunk := handle.read(1 << 20):
            digest.update(chunk)
    return digest.hexdigest()


def verify_artifact(root: Path) -> ArtifactIdentity:
    """Verify every pinned file; reject links, extras, missing files and writable modes."""
    try:
        st = os.lstat(root)
    except OSError:
        raise ArtifactError("scanner artifact missing") from None
    if not stat.S_ISDIR(st.st_mode) or not root.is_absolute() or st.st_mode & 0o222:
        raise ArtifactError("scanner artifact root must be a read-only real directory")
    seen: set[str] = set()
    for dirpath, dirnames, filenames in os.walk(root, followlinks=False):
        rel_dir = os.path.relpath(dirpath, root)
        for name in dirnames:
            rel = os.path.normpath(os.path.join(rel_dir, name))
            mode = os.lstat(os.path.join(dirpath, name)).st_mode
            if rel not in _DIRS or not stat.S_ISDIR(mode) or mode & 0o222:
                raise ArtifactError("unexpected artifact directory")
        for name in filenames:
            rel = os.path.normpath(os.path.join(rel_dir, name))
            path = Path(dirpath) / name
            mode = os.lstat(path).st_mode
            if rel not in ARTIFACT_FILES or mode & 0o222:
                raise ArtifactError("unexpected or writable artifact file")
            if _hash_file(path) != ARTIFACT_FILES[rel]:
                raise ArtifactError(f"artifact hash mismatch: {rel}")
            seen.add(rel)
    if seen != set(ARTIFACT_FILES):
        raise ArtifactError("artifact file missing")
    return ArtifactIdentity(SEMGREP_VERSION, WHEEL_SHA256, files_digest())


def install_artifact(wheel: Path, dest: Path) -> ArtifactIdentity:
    """Extract only the pinned files from the hash-verified wheel into a new directory."""
    if _hash_file(wheel) != WHEEL_SHA256:
        raise ArtifactError("wheel hash mismatch")
    if os.path.lexists(dest):
        raise ArtifactError("destination already exists")
    os.makedirs(dest.parent, mode=0o700, exist_ok=True)
    os.mkdir(dest, 0o700)
    os.mkdir(dest / "libs", 0o700)
    with zipfile.ZipFile(wheel) as archive:
        for rel, expected in ARTIFACT_FILES.items():
            data = archive.read(_MEMBER_PREFIX + rel)
            if hashlib.sha256(data).hexdigest() != expected:
                raise ArtifactError(f"wheel member hash mismatch: {rel}")
            fd = os.open(dest / rel, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW, 0o600)
            with os.fdopen(fd, "wb") as handle:
                handle.write(data)
                handle.flush()
                os.fsync(handle.fileno())
            os.chmod(dest / rel, 0o555 if rel == "semgrep-core" else 0o444)
    os.chmod(dest / "libs", 0o555)
    os.chmod(dest, 0o555)
    return verify_artifact(dest)


def main(argv: list[str]) -> int:
    if len(argv) != 3 or argv[0] not in ("install", "verify"):
        sys.stderr.write("usage: install WHEEL DEST | verify DIR -\n")
        return 2
    try:
        if argv[0] == "install":
            identity = install_artifact(Path(argv[1]).resolve(), Path(argv[2]).absolute())
        else:
            identity = verify_artifact(Path(argv[1]).absolute())
    except (ArtifactError, OSError, KeyError, zipfile.BadZipFile) as exc:
        sys.stderr.write(f"artifact error: {exc}\n")
        return 1
    sys.stdout.write(json.dumps(vars(identity)) + "\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
