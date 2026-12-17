"""Remove export-only PLY attributes from a separate Town06 scene copy."""
from pathlib import Path
from collections import Counter
import json
import tempfile
import time
import xml.etree.ElementTree as ET

import numpy as np


STANDARD = ["x", "y", "z", "nx", "ny", "nz", "s", "t"]
FACE_DTYPE = np.dtype([("size", "u1"), ("indices", "<i4", (3,))])


def convert_ply(source, target):
    """Preserve standard vertex values and triangle bytes exactly."""
    with source.open("rb") as reader:
        header, properties = [], []
        vertex_count = face_count = None
        element = None
        while True:
            raw = reader.readline()
            if not raw:
                raise ValueError(f"Incomplete PLY header: {source}")
            header.append(raw)
            parts = raw.decode("utf-8").strip().split()
            if parts[:2] == ["format", "binary_little_endian"]:
                pass
            elif parts and parts[0] == "format":
                raise ValueError(f"Unsupported PLY encoding: {source}")
            elif parts[:2] == ["element", "vertex"]:
                vertex_count, element = int(parts[2]), "vertex"
            elif parts[:2] == ["element", "face"]:
                face_count, element = int(parts[2]), "face"
            elif parts and parts[0] == "element":
                raise ValueError(f"Unsupported PLY element: {source}")
            elif parts and parts[0] == "property":
                if element == "vertex":
                    if len(parts) != 3 or parts[1] != "float":
                        raise ValueError(f"Unsupported vertex property: {source}")
                    properties.append(parts[2])
                elif parts != ["property", "list", "uchar", "int", "vertex_indices"]:
                    raise ValueError(f"Unsupported face property: {source}")
            if parts == ["end_header"]:
                break
        if vertex_count is None or face_count is None:
            raise ValueError(f"Missing PLY element counts: {source}")
        if properties not in (STANDARD, STANDARD + ["属性_0", "属性_1", "属性_2"]):
            raise ValueError(f"Unexpected vertex fields {properties}: {source}")

        target.parent.mkdir(parents=True, exist_ok=True)
        with target.open("xb") as writer:
            for line in header:
                parts = line.decode("utf-8").strip().split()
                if len(parts) == 3 and parts[:2] == ["property", "float"]:
                    if parts[2] not in STANDARD:
                        continue
                writer.write(line)
            for offset in range(0, vertex_count, 65536):
                count = min(65536, vertex_count - offset)
                block = reader.read(count * len(properties) * 4)
                if len(block) != count * len(properties) * 4:
                    raise ValueError(f"Truncated vertex data: {source}")
                if len(properties) == 8:
                    writer.write(block)
                else:
                    vertices = np.frombuffer(block, dtype="<f4").reshape(count, len(properties))
                    writer.write(vertices[:, :8].tobytes())
            for offset in range(0, face_count, 65536):
                count = min(65536, face_count - offset)
                block = reader.read(count * FACE_DTYPE.itemsize)
                if len(block) != count * FACE_DTYPE.itemsize:
                    raise ValueError(f"Truncated triangle data: {source}")
                faces = np.frombuffer(block, dtype=FACE_DTYPE)
                if np.any(faces["size"] != 3):
                    raise ValueError(f"Non-triangle face: {source}")
                if np.any(faces["indices"] < 0) or np.any(faces["indices"] >= vertex_count):
                    raise ValueError(f"Invalid triangle index: {source}")
                writer.write(block)
            if reader.read(1):
                raise ValueError(f"Unexpected trailing PLY data: {source}")
    return vertex_count, face_count, len(properties) > 8


def main():
    start = time.time()
    base = Path(__file__).resolve().parent
    source_dir = base / "rf-baseline"
    destination = base / "rf-compute"
    if destination.exists():
        raise SystemExit(f"Destination already exists; nothing changed: {destination}")
    tree = ET.parse(source_dir / "scene-rf.xml")
    root = tree.getroot()
    shapes = root.findall("shape")
    staging = Path(tempfile.mkdtemp(prefix=".rf-compute-building-", dir=base))
    print("Creating a separate scene copy:", staging, flush=True)
    stats = Counter()
    for index, shape in enumerate(shapes, 1):
        if shape.get("type") != "ply" or shape.find("transform") is not None:
            raise ValueError("Expected exported PLY with world coordinates already baked")
        filename = shape.find("string[@name='filename']")
        relative = Path(filename.get("value"))
        source = (source_dir / relative).resolve()
        relative = source.relative_to(source_dir.resolve())
        vertices, faces, changed = convert_ply(source, staging / relative)
        filename.set("value", relative.as_posix())
        stats.update(meshes=1, vertices=vertices, faces=faces, meshes_cleaned=int(changed))
        if index % 10000 == 0 or index == len(shapes):
            print(f"Processed {index}/{len(shapes)} meshes", flush=True)
    expected = {"meshes": 86793, "vertices": 11774475, "faces": 11996577,
                "meshes_cleaned": 76259}
    if dict(stats) != expected:
        raise ValueError(f"Unexpected counts: {dict(stats)}; original scene is unchanged")
    tree.write(staging / "scene.xml", encoding="utf-8", xml_declaration=True)
    (staging / "conversion-summary.json").write_text(
        json.dumps(dict(stats), indent=2) + "\n", encoding="utf-8")
    staging.rename(destination)
    print("Removed custom fields from meshes:", stats["meshes_cleaned"], flush=True)
    print("Preserved vertices:", stats["vertices"], flush=True)
    print("Preserved triangles:", stats["faces"], flush=True)
    print("New scene:", destination / "scene.xml", flush=True)
    print("Elapsed seconds: %.2f" % (time.time() - start), flush=True)
    print("TOWN06_RF_COMPUTE_READY", flush=True)


if __name__ == "__main__":
    main()
