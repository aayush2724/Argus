"""Check the pinned Docker archive without extracting or running it."""
import hashlib
import json
import posixpath
import sys
import tarfile
from pathlib import Path, PurePosixPath

CONFIG = "sha256:8992dc6a2cd2d075316dd580003d230c925012b6862b73f148abe0cc826854b2"
LIMIT = 100 * 1024 * 1024


def require(condition, message):
    if not condition:
        raise SystemExit(message)


path = Path(sys.argv[1])
require(path.is_file() and not path.is_symlink() and 0 < path.stat().st_size < LIMIT,
        "Expected a regular Docker archive smaller than 100 MiB")
with tarfile.open(path, "r:") as archive:
    members = {}
    for item in archive:
        name = PurePosixPath(item.name)
        require(not name.is_absolute() and ".." not in name.parts and
                str(name) == item.name and item.name not in members and
                (item.isfile() or item.isdir() or item.issym()), "Unsafe archive member")
        members[item.name] = item
        require(len(members) <= 32, "Unexpected archive member count")

    def regular(name):
        item = members.get(name)
        require(item is not None and item.isfile(), f"Missing regular member: {name}")
        return archive.extractfile(item)

    def metadata(name):
        with regular(name) as f:
            data = f.read(65537)
        require(len(data) <= 65536, "Oversized archive metadata")
        return data

    images = json.loads(metadata("manifest.json"))
    require(isinstance(images, list) and len(images) == 1, "Expected one image")
    image = images[0]
    raw_config = metadata(image["Config"])
    require("sha256:" + hashlib.sha256(raw_config).hexdigest() == CONFIG, "Wrong image config digest")
    config = json.loads(raw_config)
    require((config["os"], config["architecture"]) == ("linux", "amd64"), "Wrong platform")
    require(config["rootfs"]["type"] == "layers", "Unexpected root filesystem type")
    require(not any(config["config"].get(k) for k in ("Volumes", "Healthcheck", "OnBuild")),
            "Unexpected image runtime metadata")
    layers = image["Layers"]
    diff_ids = config["rootfs"]["diff_ids"]
    require(len(layers) == len(diff_ids) == 1, "Unexpected layer count")
    for name, expected in zip(layers, diff_ids):
        with regular(name) as f:
            require("sha256:" + hashlib.file_digest(f, "sha256").hexdigest() == expected,
                    "Wrong uncompressed layer digest")
    for item in members.values():
        if item.issym():
            target = posixpath.normpath(posixpath.join(posixpath.dirname(item.name), item.linkname))
            require(target in layers and not posixpath.isabs(item.linkname), "Unexpected legacy link")
    print("Verified pinned linux/amd64 config and uncompressed layer:", CONFIG)
with path.open("rb") as f:
    print(hashlib.file_digest(f, "sha256").hexdigest(), " fixture.tar")
