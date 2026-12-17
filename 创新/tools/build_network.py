#!/usr/bin/env python3
"""Build one experiment against a configured, already built ns-3 SDK."""

import hashlib
import json
import os
from pathlib import Path
import subprocess

ROOT = Path(__file__).resolve().parents[1]


def digest(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def build_target(target):
    target = Path(target).resolve()
    local_file = ROOT / "environment/local-paths.json"
    local = json.loads(local_file.read_text()) if local_file.exists() else {}
    ns3 = Path(os.environ.get("NS3_ROOT", local.get("NS3_ROOT", ROOT / "third_party/ns-3-dev"))).expanduser().resolve()
    libraries = Path(os.environ.get("NS3_LIBRARY_DIR", local.get("NS3_LIBRARY_DIR", ns3 / "build/lib"))).expanduser().resolve()
    sysroot = Path(os.environ.get("NS3_SYSROOT", local.get("NS3_SYSROOT", "/usr"))).expanduser().resolve()
    compat = Path(os.environ.get("NS3_COMPAT_LIB_DIR", local.get("NS3_COMPAT_LIB_DIR", sysroot / "lib/x86_64-linux-gnu"))).expanduser().resolve()
    compiler = os.environ.get("CXX", "g++")
    index = json.loads((ROOT / "environment/header-index.json").read_text())
    include = target / "build/include/ns3"
    include.mkdir(parents=True, exist_ok=True)
    for name, relative in index["headers"].items():
        source = ns3 / relative
        if not source.exists():
            source = ROOT / "environment/generated-headers" / name
        if not source.exists():
            raise FileNotFoundError(f"Missing ns-3 header {name}. Check NS3_ROOT or build the matching SDK.")
        destination = include / name
        if destination.is_symlink():
            destination.unlink()
        destination.symlink_to(source.resolve())

    frozen = json.loads((ROOT / "environment/legacy-build-recipe.json").read_text())
    names = sorted({Path(name).name for name in frozen["link_libraries_sha256"] if "libns3-dev-" in name})
    library_files = [libraries / name for name in names]
    for file in library_files:
        if not file.exists():
            raise FileNotFoundError(f"Missing {file}. Set NS3_ROOT to the built VaN3Twin SDK.")
    compatibility_links = target / "build/compat-libs"
    compatibility_links.mkdir(exist_ok=True)
    for name, relative in index["libs"].items():
        source = compat / relative
        if source.exists():
            destination = compatibility_links / name
            if destination.is_symlink():
                destination.unlink()
            destination.symlink_to(source.resolve())
    search = [libraries, compatibility_links, sysroot / "lib/x86_64-linux-gnu", sysroot / "lib"]
    library_path = ":".join(str(path) for path in search)
    binary = target / "bin/crossroad-reception"
    binary.parent.mkdir(exist_ok=True)
    command = [
        compiler, "-std=gnu++17", "-O2", "-DNDEBUG", "-DNS3_BUILD_PROFILE_OPTIMIZED",
        "-DHAVE_GSL", "-DHAVE_LIBXML2", "-DHAVE_SQLITE3",
        "-I" + str(include.parent), "-I" + str(sysroot / "include/libxml2"),
        "-I" + str(sysroot / "include/opencv4"), "-idirafter", str(sysroot / "include"),
        "-include", "cstdint", "-include", "limits", "-include", "algorithm",
        str(target / "crossroad-reception.cc"), "-o", str(binary),
        "-Wl,-rpath-link," + library_path, "-Wl,-rpath," + library_path,
        "-Wl,--no-as-needed", *[str(path) for path in library_files],
    ]
    log = target / "build/build.log"
    with log.open("w") as stream:
        result = subprocess.run(command, cwd=target, stdout=stream, stderr=subprocess.STDOUT)
    if result.returncode:
        print(log.read_text()[-14000:])
        raise SystemExit(result.returncode)
    report = {
        "binary": str(binary), "binary_sha256": digest(binary),
        "source_sha256": {file.name: digest(file) for file in target.iterdir() if file.suffix in {".cc", ".h"}},
        "runtime_library_path": library_path,
        "commands": [{"command": command, "cwd": str(target)}],
        "reused_libraries": len(library_files),
        "link_libraries_sha256": {str(path): digest(path) for path in library_files},
    }
    (target / "build-report.json").write_text(json.dumps(report, indent=2) + "\n")
    print(json.dumps({"binary": str(binary), "libraries": len(library_files), "sha256": report["binary_sha256"]}))
