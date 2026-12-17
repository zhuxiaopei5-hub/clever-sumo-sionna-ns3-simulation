"""Prepare a Town06 scene with XML-declared movable vehicle slots.

Sionna 1.0.1 accepts radio devices/materials through Scene.add(), but does not
accept SceneObject there. Declaring a small pool of car meshes in XML lets the
existing SceneObject position/orientation setters move them at runtime.
"""
from pathlib import Path
import json
import struct
import xml.etree.ElementTree as ET

BASE = Path(__file__).resolve().parent
DEST = BASE / "rf-dynamic-slots"
STATIC_SCENE = BASE / "rf-merged" / "scene.xml"
CAR_SOURCE = (BASE.parent / "source/VaN3Twin-master/src/sionna/scenarios/"
              "SionnaSimplifiedCircleScenario/meshes/car_1.ply")
SLOT_COUNT = 20


def read_vehicle_mesh(path):
    with path.open("rb") as stream:
        properties, element = [], None
        vertex_count = face_count = None
        while True:
            line = stream.readline()
            if not line:
                raise ValueError("Truncated PLY header")
            parts = line.decode("ascii").strip().split()
            if parts[:3] == ["format", "binary_little_endian", "1.0"]:
                pass
            elif parts[:2] == ["element", "vertex"]:
                vertex_count, element = int(parts[2]), "vertex"
            elif parts[:2] == ["element", "face"]:
                face_count, element = int(parts[2]), "face"
            elif parts and parts[0] == "property" and element == "vertex":
                if parts[1] != "float":
                    raise ValueError("Unsupported vertex property")
                properties.append(parts[2])
            elif parts == ["end_header"]:
                break
        if properties != ["x", "y", "z", "s", "t"]:
            raise ValueError("Unexpected car mesh vertex properties")
        vertices = [struct.unpack("<5f", stream.read(20)) for _ in range(vertex_count)]
        faces = []
        for _ in range(face_count):
            record = stream.read(13)
            if len(record) != 13 or record[0] != 3:
                raise ValueError("Expected triangular binary PLY faces")
            faces.append(struct.unpack("<Biii", record))
        if stream.read(1):
            raise ValueError("Unexpected trailing mesh bytes")
    return vertices, faces


def main():
    if DEST.exists():
        raise SystemExit("Destination exists; nothing changed: %s" % DEST)
    if not STATIC_SCENE.is_file() or not CAR_SOURCE.is_file():
        raise SystemExit("Town06 baseline scene or project car mesh is missing")
    vertices, faces = read_vehicle_mesh(CAR_SOURCE)
    DEST.mkdir()
    (DEST / "meshes").mkdir()
    mesh_path = DEST / "meshes" / "car_local.ply"
    with mesh_path.open("xb") as stream:
        stream.write(("ply\nformat binary_little_endian 1.0\n"
                      "element vertex %d\n" % len(vertices)).encode("ascii"))
        for name in ("x", "y", "z", "s", "t"):
            stream.write(("property float %s\n" % name).encode("ascii"))
        stream.write(("element face %d\n" % len(faces)).encode("ascii"))
        stream.write(b"property list uchar int vertex_indices\nend_header\n")
        for x, y, z, s, t in vertices:
            # Source car PLY is Y-up and its lateral origin is offset by -10 m.
            # Convert to X-forward/Y-lateral/Z-up and center the body in Z.
            stream.write(struct.pack("<5f", x, z + 10.0, y - 0.9, s, t))
        for face in faces:
            stream.write(struct.pack("<Biii", *face))

    tree = ET.parse(STATIC_SCENE)
    root = tree.getroot()
    for shape in root.findall("shape"):
        filename = shape.find("string[@name='filename']")
        if filename is not None and filename.get("value") == "meshes/town06_static.ply":
            filename.set("value", "../rf-merged/meshes/town06_static.ply")
    first_shape = root.find("shape")
    material = ET.Element("bsdf", {"type": "diffuse", "id": "mat-car-proxy",
                                     "name": "mat-car-proxy"})
    ET.SubElement(material, "rgb", {"name": "reflectance", "value": "0.2 0.2 0.2"})
    if first_shape is None:
        root.append(material)
    else:
        root.insert(list(root).index(first_shape), material)
    for slot in range(1, SLOT_COUNT + 1):
        shape = ET.SubElement(root, "shape", {
            "type": "ply", "id": "mesh-car_%d" % slot,
            "name": "mesh-car_%d" % slot,
        })
        ET.SubElement(shape, "string", {"name": "filename", "value": "meshes/car_local.ply"})
        ET.SubElement(shape, "boolean", {"name": "face_normals", "value": "true"})
        ET.SubElement(shape, "ref", {"name": "bsdf", "id": "mat-car-proxy"})
    tree.write(DEST / "scene.xml", encoding="utf-8", xml_declaration=True)
    (DEST / "manifest.json").write_text(json.dumps({
        "scene": str(DEST / "scene.xml"), "slot_count": SLOT_COUNT,
        "vehicle_mesh_source": str(CAR_SOURCE),
        "vehicle_mesh_vertices": len(vertices), "vehicle_mesh_triangles": len(faces),
        "mesh_axes": "source (x,y,z) -> model (x,z+10,y-0.9); local X forward, Z up",
        "slot_names_expected": ["car_%d" % i for i in range(1, SLOT_COUNT + 1)],
        "dynamic_add_supported_in_installed_sionna": False,
        "dynamic_transform_method": "move XML-loaded SceneObject.position/orientation",
    }, indent=2) + "\n")
    print("动态车辆槽位数：", SLOT_COUNT, flush=True)
    print("车辆网格：%d 个顶点，%d 个三角面" % (len(vertices), len(faces)), flush=True)
    print("场景：", DEST / "scene.xml", flush=True)
    print("TOWN06_DYNAMIC_SLOTS_READY", flush=True)


if __name__ == "__main__":
    main()
