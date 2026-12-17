#!/usr/bin/env python3
"""Restore the bundled, hashed historical experiment logs."""

import argparse
import hashlib
import json
from pathlib import Path
import tarfile

ROOT = Path(__file__).resolve().parents[1]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("names", nargs="*", help="Archive names from evidence/archives.json, or all when omitted")
    args = parser.parse_args()
    manifest = json.loads((ROOT / "evidence/archives.json").read_text())
    for name in args.names or manifest:
        entry = manifest[name]
        source = ROOT / "evidence" / name
        assert hashlib.sha256(source.read_bytes()).hexdigest() == entry["sha256"], name
        count = 0
        with tarfile.open(source) as archive:
            for member in archive:
                destination = (ROOT / member.name).resolve()
                if not member.isfile() or not destination.is_relative_to(ROOT):
                    raise ValueError(f"Unexpected archive member {member.name}")
                data = archive.extractfile(member).read()
                if destination.exists():
                    if destination.read_bytes() != data:
                        raise FileExistsError(f"Different existing output {destination}. Restore in a fresh checkout.")
                else:
                    destination.parent.mkdir(parents=True, exist_ok=True)
                    destination.write_bytes(data)
                count += 1
        print(f"Restored {name}, {count} files")


if __name__ == "__main__":
    main()
