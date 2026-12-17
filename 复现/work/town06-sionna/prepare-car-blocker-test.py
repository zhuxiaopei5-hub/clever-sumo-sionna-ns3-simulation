"""Build an isolated Town06 scene with one project-native low-poly car blocker.

The baseline merged Town06 scene is left untouched. The source vehicle mesh is
the low-poly car used by VaN3Twin's SionnaSimplifiedCircleScenario.
"""
from pathlib import Path
import json
import math
import shutil
import struct
import xml.etree.ElementTree as ET


BASE = Path(__file__).resolve().parent
DEST = BASE / "rf-car-blocker-test"
SCENE = BASE / "rf-merged" / "scene.xml"
MESH_SOURCE = (BASE.parent / "source/VaN3Twin-master/src/sionna/scenarios/"
               "SionnaSimplifiedCircleScenario/meshes/car_1.ply")
ROAD_POINTS = BASE / "town06-carla-road-points.json"


def read_car_mesh(source):
    with source.open("rb") as stream:
        properties, element = [], None
        vertex_count = face_count = None
        while True:
            line = stream.readline()
            if not line:
                raise ValueError("Truncated source PLY header")
            parts = line.decode("ascii").strip().split()
            if parts[:2] == ["format", "binary_little_endian"]:
                if parts != ["format", "binary_little_endian", "1.0"]:
                    raise ValueError("Unsupported source PLY format")
            elif parts[:2] == ["element", "vertex"]:
                vertex_count, element = int(parts[2]), "vertex"
            elif parts[:2] == ["element", "face"]:
                face_count, element = int(parts[2]), "face"
            elif parts and parts[0] == "property" and element == "vertex":
                if parts[1] != "float":
                    raise ValueError("Unsupported vertex property")
                properties.append(parts[2])
            elif parts and parts[0] == "property" and element == "face":
                if parts != ["property", "list", "uchar", "int", "vertex_indices"]:
                    raise ValueError("Unsupported face property")
            if parts == ["end_header"]:
                break
        if properties != ["x", "y", "z", "s", "t"] or not vertex_count or not face_count:
            raise ValueError("Unexpected low-poly car PLY layout")
        vertices = [struct.unpack("<5f", stream.read(20)) for _ in range(vertex_count)]
        faces = []
        for _ in range(face_count):
            raw = stream.read(13)
            if len(raw) != 13:
                raise ValueError("Truncated source PLY faces")
            count = raw[0]
            if count != 3:
                raise ValueError("Expected triangular car mesh")
            faces.append(struct.unpack("<Biii", raw))
        if stream.read(1):
            raise ValueError("Unexpected trailing source PLY bytes")
    return vertices, faces


def select_road_point(records, s):
    found = [point for point in records
             if point["road_id"] == 3 and point["lane_id"] == 3
             and abs(point["s"] - s) < 1e-5]
    if len(found) != 1:
        raise ValueError("Expected a unique road 3/lane 3 sample at s=%s" % s)
    return found[0]


def main():
    if DEST.exists():
        raise SystemExit("Destination exists; nothing changed: %s" % DEST)
    for path in (SCENE, MESH_SOURCE, ROAD_POINTS):
        if not path.is_file():
            raise SystemExit("Required input is missing: %s" % path)

    records = json.loads(ROAD_POINTS.read_text())
    tx_road, rx_road = select_road_point(records, 10.0), select_road_point(records, 20.0)
    tx = (tx_road["x"], -tx_road["y"], tx_road["z"] + 1.5)
    rx = (rx_road["x"], -rx_road["y"], rx_road["z"] + 1.5)
    dx, dy = rx[0] - tx[0], rx[1] - tx[1]
    length = math.hypot(dx, dy)
    if length < 5.0:
        raise ValueError("Control link is too short for a vehicle blocker")
    yaw = math.atan2(dy, dx)
    center_x, center_y = (tx[0] + rx[0]) / 2, (tx[1] + rx[1]) / 2
    ground_z = (tx_road["z"] + rx_road["z"]) / 2

    vertices, faces = read_car_mesh(MESH_SOURCE)
    DEST.mkdir()
    (DEST / "meshes").mkdir()
    out_mesh = DEST / "meshes" / "car_blocker.ply"
    with out_mesh.open("xb") as stream:
        stream.write(("ply\nformat binary_little_endian 1.0\n"
                      "element vertex %d\n" % len(vertices)).encode("ascii"))
        for name in ("x", "y", "z", "s", "t"):
            stream.write(("property float %s\n" % name).encode("ascii"))
        stream.write(("element face %d\n" % len(faces)).encode("ascii"))
        stream.write(b"property list uchar int vertex_indices\nend_header\n")
        for x, y, z, s, t in vertices:
            # The original Blender mesh is Y-up and offset by -10 m in Z.
            # Convert it to Town06's (x, y, z-up) frame, then place it on the
            # midpoint of the validated straight road link.
            local_x, local_y, local_z = x, z + 10.0, y
            world_x = center_x + math.cos(yaw) * local_x - math.sin(yaw) * local_y
            world_y = center_y + math.sin(yaw) * local_x + math.cos(yaw) * local_y
            stream.write(struct.pack("<5f", world_x, world_y,
                                     ground_z + local_z, s, t))
        for face in faces:
            stream.write(struct.pack("<Biii", *face))

    tree = ET.parse(SCENE)
    root = tree.getroot()
    for shape in root.findall("shape"):
        filename = shape.find("string[@name='filename']")
        if filename is not None and filename.get("value") == "meshes/town06_static.ply":
            filename.set("value", "../rf-merged/meshes/town06_static.ply")
    # Match the diffuse BSDF structure used by the repository's own vehicle
    # meshes. The material is deliberately a generic proxy, not calibrated.
    metal = ET.Element("bsdf", {"type": "diffuse", "id": "mat-car-proxy",
                                 "name": "mat-car-proxy"})
    ET.SubElement(metal, "rgb", {"name": "reflectance", "value": "0.2 0.2 0.2"})
    first_shape = root.find("shape")
    if first_shape is None:
        root.append(metal)
    else:
        root.insert(list(root).index(first_shape), metal)
    shape = ET.SubElement(root, "shape", {"type": "ply", "id": "mesh-car_blocker",
                                           "name": "mesh-car_blocker"})
    ET.SubElement(shape, "string", {"name": "filename", "value": "meshes/car_blocker.ply"})
    ET.SubElement(shape, "boolean", {"name": "face_normals", "value": "true"})
    ET.SubElement(shape, "ref", {"name": "bsdf", "id": "mat-car-proxy"})
    tree.write(DEST / "scene.xml", encoding="utf-8", xml_declaration=True)

    manifest = {
        "scene": str(DEST / "scene.xml"),
        "source_vehicle_mesh": str(MESH_SOURCE),
        "vehicle_mesh_vertices": len(vertices), "vehicle_mesh_triangles": len(faces),
        "tx_m": list(tx), "rx_m": list(rx), "vehicle_center_m": [center_x, center_y, ground_z],
        "vehicle_yaw_rad": yaw, "blocker": "VaN3Twin low-poly car proxy, metal material",
        "baseline_untouched": True,
    }
    (DEST / "manifest.json").write_text(json.dumps(manifest, indent=2) + "\n")
    print("TX:", tx, flush=True)
    print("RX:", rx, flush=True)
    print("Blocker center:", manifest["vehicle_center_m"], flush=True)
    print("Low-poly car mesh: %d vertices, %d triangles" % (len(vertices), len(faces)), flush=True)
    print("Separate test scene:", DEST / "scene.xml", flush=True)
    print("CAR_BLOCKER_SCENE_READY", flush=True)


if __name__ == "__main__":
    main()
