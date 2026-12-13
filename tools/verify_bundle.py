#!/usr/bin/env python3
"""Verify experiment sources, cached channel inputs, archives, and images."""

import hashlib
import json
from pathlib import Path
import sys

from check_markdown_images import check_images

ROOT = Path(__file__).resolve().parents[1]


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def main():
    export = json.loads((ROOT / "environment/export-manifest.json").read_text())
    for name, entry in export["files"].items():
        expected = entry.get("packaged_sha256", entry.get("sha256"))
        assert digest(ROOT / name) == expected, name
    print(f"PASS {len(export['files'])} exported application and resource hashes")

    source = json.loads((ROOT / "environment/ns3-source-manifest.json").read_text())
    for name, expected in source["files"].items():
        assert digest(ROOT / "third_party/ns-3-dev" / name) == expected, name
    print(f"PASS {len(source['files'])} framework source hashes")

    inputs = ROOT / "workspace/straight-road-reception/inputs/straight-24s"
    config = json.loads((inputs / "input-config.json").read_text())
    for file, field in (("mobility.csv", "mobility_sha256"), ("channels.csv", "channels_sha256")):
        assert digest(inputs / file) == config[field], file
    print("PASS recorded mobility and Sionna channel hashes")

    archives = json.loads((ROOT / "evidence/archives.json").read_text())
    for name, entry in archives.items():
        assert digest(ROOT / "evidence" / name) == entry["sha256"], name
    print(f"PASS {len(archives)} historical evidence archives")

    documents = [ROOT / "README.md", *sorted((ROOT / "docs").glob("*.md")), *sorted((ROOT / "reports").rglob("*.md"))]
    for directory in ("straight-road-reception", "straight-road-monitor-v2"):
        documents.extend((ROOT / "workspace" / directory).glob("*.md"))
    count = 0
    for document in documents:
        images, errors = check_images(document)
        if errors:
            raise ValueError("\n".join(errors))
        count += images
    print(f"PASS {count} relative Markdown images in {len(documents)} documents")
    return 0


if __name__ == "__main__":
    sys.exit(main())
