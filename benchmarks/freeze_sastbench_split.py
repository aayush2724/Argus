"""Freeze the pinned dataset's scorer-only split using reviewed GitHub family data."""

import argparse
from collections import Counter, defaultdict
import hashlib
import json
import os
from pathlib import Path
import random
import re
from urllib.parse import urlsplit


DATASET_SHA256 = "57c765633bdefc2130d3725dd9648bc49b85456e4dd733c55f49d44d883c9487"
SEED = 42
DEV_TARGET = 150


def digest(data):
    return hashlib.sha256(data).hexdigest()


def repository(url):
    parts = urlsplit(url)
    name = parts.path.strip("/").removesuffix(".git").lower()
    if ((parts.scheme, parts.netloc) != ("https", "github.com") or parts.query or parts.fragment
            or not re.fullmatch(r"[a-z0-9_.-]+/[a-z0-9_.-]+", name)):
        raise ValueError("Unexpected repository identity")
    return name


def family(meta):
    seen = set()
    while meta is not None:
        if meta["id"] in seen:
            raise ValueError("Cycle in repository family")
        seen.add(meta["id"])
        if not meta["isFork"]:
            return meta["nameWithOwner"].lower()
        meta = meta["parent"]
    return None


def freeze(data_path, metadata_path):
    raw = data_path.read_bytes()
    if digest(raw) != DATASET_SHA256:
        raise ValueError("Dataset pin mismatch")
    meta_bytes = metadata_path.read_bytes()
    meta = json.loads(meta_bytes)
    rows = json.loads(raw)
    names = {repository(row["repo_url"]) for row in rows}
    if set(meta) != names:
        raise ValueError("Family metadata does not match all dataset repositories")
    parents = {name: name for name in names}

    def root(name):
        while parents[name] != name:
            name = parents[name]
        return name

    def union(left, right):
        left, right = sorted((root(left), root(right)))
        parents[right] = left

    families = {}
    unresolved = set()
    for name in sorted(names):
        canonical = family(meta[name])
        if canonical is None:
            unresolved.add(name)
        else:
            union(name, families.setdefault(canonical, name))
    commits = {}
    grouped = Counter()
    for row in rows:
        name, commit = repository(row["repo_url"]), row["commit_hash"]
        if not re.fullmatch(r"[a-f0-9]{40}", commit):
            raise ValueError("Invalid commit identifier")
        union(name, commits.setdefault(commit, name))
        grouped[row["repo_url"], commit] += 1
        if set(row["to_analyzer"]) != {"commit_context", "description", "locations", "vulnerability_name",
                                      "vulnerability_type"}:
            raise ValueError("Unexpected analyzer payload fields")
    groups = defaultdict(list)
    for row in rows:
        groups[root(repository(row["repo_url"]))].append(row)
    quarantine = {root(name) for name in unresolved}
    eligible = sorted(set(groups) - quarantine)
    random.Random(SEED).shuffle(eligible)
    dev = set()
    count = 0
    for key in eligible:
        size = len(groups[key])
        if abs(DEV_TARGET - (count + size)) < abs(DEV_TARGET - count):
            dev.add(key)
            count += size
    split = {"dev": [], "held_out": [], "quarantine": []}
    counts = {key: Counter() for key in split}
    for key in sorted(groups):
        bucket = "quarantine" if key in quarantine else "dev" if key in dev else "held_out"
        split[bucket].extend(row["finding_id"] for row in groups[key])
        counts[bucket].update(row["ground_truth"] for row in groups[key])
    assigned = [finding for ids in split.values() for finding in ids]
    if len(set(assigned)) != len(rows) or not all(len(counts[key]) == 2 for key in ("dev", "held_out")):
        raise ValueError("Duplicate IDs, missing findings or missing class")
    return {"version": "argus-sastbench-split-v1", "dataset_sha256": digest(raw),
            "family_metadata_sha256": digest(meta_bytes), "seed": SEED, "target_dev": DEV_TARGET,
            "raw_repo_commit_groups": len(grouped), "repository_family_groups": len(groups),
            "counts": counts, "groups": {name: root(name) for name in sorted(names)}, "split": split}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for arg in ("dataset", "github_metadata", "output"):
        parser.add_argument(arg, type=Path)
    args = parser.parse_args()
    result = freeze(args.dataset, args.github_metadata)
    payload = (json.dumps(result, sort_keys=True, indent=2) + "\n").encode()
    fd = os.open(args.output, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    with os.fdopen(fd, "wb") as output:
        output.write(payload)
    print(f"ARGUS_SASTBENCH_SPLIT_V1 sha256:{digest(payload)}")
    print(json.dumps(result["counts"], sort_keys=True))
    print(f"{result['raw_repo_commit_groups']} raw repository/commit groups")


if __name__ == "__main__":
    main()
