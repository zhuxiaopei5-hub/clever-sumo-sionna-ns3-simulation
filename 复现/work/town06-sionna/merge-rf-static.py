"""Concatenate Town06 static PLYs without simplifying or welding geometry."""
from copy import deepcopy
from pathlib import Path
import json
import shutil
import tempfile
import time
import xml.etree.ElementTree as ET

import numpy as np


FIELDS = ["x", "y", "z", "nx", "ny", "nz", "s", "t"]
FACE_DTYPE = np.dtype([("size", "u1"), ("indices", "<i4", (3,))])


def read_header(reader):
    vertex_count = face_count = None
    properties, element = [], None
    first = reader.readline()
    if first.strip() != b"ply":
        raise ValueError("Input is not a PLY file")
    format_ok = False
    while True:
        raw = reader.readline()
        if not raw:
            raise ValueError("Incomplete PLY header")
        parts = raw.decode("utf-8").strip().split()
        if parts == ["format", "binary_little_endian", "1.0"]:
            format_ok = True
        elif parts[:2] == ["element", "vertex"]:
            vertex_count, element = int(parts[2]), "vertex"
        elif parts[:2] == ["element", "face"]:
            face_count, element = int(parts[2]), "face"
        elif parts and parts[0] == "element":
            raise ValueError("Unexpected PLY element")
        elif parts and parts[0] == "property":
            if element == "vertex":
                if len(parts) != 3 or parts[1] != "float":
                    raise ValueError("Unexpected vertex property")
                properties.append(parts[2])
            elif parts != ["property", "list", "uchar", "int", "vertex_indices"]:
                raise ValueError("Unexpected face property")
        if parts == ["end_header"]:
            break
    if not format_ok or properties != FIELDS or vertex_count is None or face_count is None:
        raise ValueError("Expected the cleaned binary PLY layout")
    return vertex_count, face_count


def merge_scene(source_xml, destination, expected):
    start = time.time()
    source_xml, destination = Path(source_xml).resolve(), Path(destination).resolve()
    if destination.exists():
        raise ValueError(f"Destination already exists; not overwritten: {destination}")
    root = ET.parse(source_xml).getroot()
    shapes = root.findall("shape")
    if len(shapes) != expected["meshes"]:
        raise ValueError("Unexpected input mesh count")
    if expected["vertices"] >= 2**31:
        raise ValueError("Vertex count exceeds signed 32-bit face indices")
    refs = [s.findall("ref") for s in shapes]
    if any(len(items) != 1 or items[0].get("name") != "bsdf" for items in refs):
        raise ValueError("Expected one material reference per shape")
    material_ids = {items[0].get("id") for items in refs}
    if len(material_ids) != 1:
        raise ValueError("This baseline merge requires one shared material")
    material_id = next(iter(material_ids))
    staging = Path(tempfile.mkdtemp(prefix=".rf-merged-building-", dir=destination.parent))
    mesh_dir = staging / "meshes"
    mesh_dir.mkdir()
    mesh_path = mesh_dir / "town06_static.ply"
    face_temp = staging / "faces.tmp"
    header = "ply\nformat binary_little_endian 1.0\n"
    header += f"element vertex {expected['vertices']}\n"
    header += "".join(f"property float {field}\n" for field in FIELDS)
    header += f"element face {expected['faces']}\n"
    header += "property list uchar int vertex_indices\nend_header\n"
    vertex_offset = face_total = 0
    lower, upper = np.full(3, np.inf), np.full(3, -np.inf)
    print("Writing separate merged scene:", staging, flush=True)
    with mesh_path.open("xb") as writer, face_temp.open("x+b") as face_writer:
        writer.write(header.encode("ascii"))
        for number, shape in enumerate(shapes, 1):
            if shape.get("type") != "ply" or shape.find("transform") is not None:
                raise ValueError("Expected PLY geometry with baked world coordinates")
            filename = shape.find("string[@name='filename']")
            if filename is None:
                raise ValueError("Missing PLY filename")
            source = (source_xml.parent / filename.get("value")).resolve()
            source.relative_to(source_xml.parent)
            with source.open("rb") as reader:
                nv, nf = read_header(reader)
                for offset in range(0, nv, 65536):
                    count = min(65536, nv - offset)
                    block = reader.read(count * 32)
                    if len(block) != count * 32:
                        raise ValueError(f"Truncated vertices: {source}")
                    points = np.frombuffer(block, dtype="<f4").reshape(count, 8)[:, :3]
                    if not np.all(np.isfinite(points)):
                        raise ValueError(f"Non-finite position: {source}")
                    lower = np.minimum(lower, points.min(axis=0))
                    upper = np.maximum(upper, points.max(axis=0))
                    writer.write(block)
                for offset in range(0, nf, 65536):
                    count = min(65536, nf - offset)
                    block = reader.read(count * 13)
                    if len(block) != count * 13:
                        raise ValueError(f"Truncated faces: {source}")
                    faces = np.frombuffer(block, dtype=FACE_DTYPE).copy()
                    if np.any(faces["size"] != 3):
                        raise ValueError(f"Non-triangle face: {source}")
                    if np.any(faces["indices"] < 0) or np.any(faces["indices"] >= nv):
                        raise ValueError(f"Invalid face index: {source}")
                    faces["indices"] += vertex_offset
                    face_writer.write(faces.tobytes())
                if reader.read(1):
                    raise ValueError(f"Unexpected trailing PLY data: {source}")
            vertex_offset += nv
            face_total += nf
            if number % 10000 == 0 or number == len(shapes):
                print(f"Merged {number}/{len(shapes)} input meshes", flush=True)
        if vertex_offset != expected["vertices"] or face_total != expected["faces"]:
            raise ValueError("Geometry counts differ from the source manifest")
        face_writer.flush()
        face_writer.seek(0)
        shutil.copyfileobj(face_writer, writer, length=4 * 1024 * 1024)
    face_temp.unlink()
    new_root = ET.Element("scene", dict(root.attrib))
    for node in root:
        if node.tag != "shape":
            new_root.append(deepcopy(node))
    shape = ET.SubElement(new_root, "shape", {"type": "ply", "id": "mesh-town06_static"})
    ET.SubElement(shape, "string", {"name": "filename", "value": "meshes/town06_static.ply"})
    ET.SubElement(shape, "ref", {"name": "bsdf", "id": material_id})
    ET.ElementTree(new_root).write(staging / "scene.xml", encoding="utf-8", xml_declaration=True)
    summary = {
        "input_meshes": len(shapes), "output_meshes": 1,
        "vertices": vertex_offset, "triangles": face_total,
        "bbox_min": lower.tolist(), "bbox_max": upper.tolist(),
        "vertex_fields": FIELDS,
        "operation": "concatenate vertices; offset triangle indices; no simplification or welding",
    }
    (staging / "merge-summary.json").write_text(json.dumps(summary, indent=2) + "\n")
    staging.rename(destination)
    print("Preserved vertices:", vertex_offset, flush=True)
    print("Preserved triangles:", face_total, flush=True)
    print("Output mesh count: 1", flush=True)
    print("New scene:", destination / "scene.xml", flush=True)
    print("Elapsed seconds: %.2f" % (time.time() - start), flush=True)
    print("TOWN06_STATIC_MERGE_OK", flush=True)


if __name__ == "__main__":
    base = Path(__file__).resolve().parent
    expected = json.loads((base / "rf-compute/conversion-summary.json").read_text())
    merge_scene(base / "rf-compute/scene.xml", base / "rf-merged", expected)
