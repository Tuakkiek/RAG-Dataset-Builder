"""Restore large dataset files from the GitHub release listed in the manifest."""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import shutil
import sys
import urllib.request
from collections import defaultdict
from pathlib import Path
from urllib.parse import quote


ROOT = Path(__file__).resolve().parents[1]
MANIFEST = ROOT / "artifacts" / "release_assets_manifest.json"
CHUNK_SIZE = 4 * 1024 * 1024


def valid_file(path: Path, digest: str, size: int) -> bool:
    if not path.is_file() or path.stat().st_size != size:
        return False
    actual = hashlib.sha256()
    with path.open("rb") as source:
        for chunk in iter(lambda: source.read(CHUNK_SIZE), b""):
            actual.update(chunk)
    return actual.hexdigest() == digest


def destination(relative: str) -> Path:
    path = (ROOT / relative).resolve()
    if not path.is_relative_to(ROOT):
        raise ValueError(f"Path outside repository: {relative}")
    return path


def download(base_url: str, parts: list[dict], target: Path, digest: str, size: int) -> None:
    target.parent.mkdir(parents=True, exist_ok=True)
    temporary = target.with_name(target.name + ".download")
    actual = hashlib.sha256()
    count = 0
    try:
        with temporary.open("wb") as output:
            for part in parts:
                part_hash = hashlib.sha256()
                part_count = 0
                url = f"{base_url}/{quote(part['name'])}"
                with urllib.request.urlopen(url, timeout=120) as response:
                    while chunk := response.read(CHUNK_SIZE):
                        output.write(chunk)
                        actual.update(chunk)
                        part_hash.update(chunk)
                        part_count += len(chunk)
                        count += len(chunk)
                if part_count != part["size"] or part_hash.hexdigest() != part["sha256"]:
                    raise ValueError(f"Checksum or size mismatch for {part['name']}")
        if count != size or actual.hexdigest() != digest:
            raise ValueError(f"Checksum or size mismatch for {target}")
        os.replace(temporary, target)
    finally:
        temporary.unlink(missing_ok=True)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--verify-only", action="store_true", help="Check local files without downloading")
    args = parser.parse_args()

    manifest = json.loads(MANIFEST.read_text(encoding="utf-8-sig"))
    base_url = (
        f"https://github.com/{manifest['repository']}/releases/download/"
        f"{quote(manifest['release_tag'])}"
    )
    groups: dict[str, list[dict]] = defaultdict(list)
    for entry in manifest["files"]:
        groups[entry["sha256"]].append(entry)

    invalid = []
    for digest, entries in groups.items():
        size = entries[0]["size"]
        paths = [destination(entry["path"]) for entry in entries]
        if any(entry["size"] != size for entry in entries):
            raise ValueError(f"Conflicting sizes for {digest}")

        source = next((path for path in paths if valid_file(path, digest, size)), None)
        if source is None and not args.verify_only:
            source = paths[0]
            print(f"Downloading {digest} ({size} bytes)", flush=True)
            download(base_url, manifest["objects"][digest]["parts"], source, digest, size)

        for path in paths:
            if valid_file(path, digest, size):
                continue
            if args.verify_only:
                invalid.append(str(path.relative_to(ROOT)))
                continue
            assert source is not None
            path.parent.mkdir(parents=True, exist_ok=True)
            temporary = path.with_name(path.name + ".download")
            try:
                shutil.copyfile(source, temporary)
                os.replace(temporary, path)
            finally:
                temporary.unlink(missing_ok=True)

    if invalid:
        print(f"Missing or invalid files: {len(invalid)}", file=sys.stderr)
        for path in invalid:
            print(path, file=sys.stderr)
        return 1
    print(f"Verified {len(manifest['files'])} files from {len(groups)} assets.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
