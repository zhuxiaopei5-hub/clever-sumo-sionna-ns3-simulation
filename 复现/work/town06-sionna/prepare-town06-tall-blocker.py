"""Create an isolated dynamic scene with one 2.4 m diagnostic blocker."""
import json
import shutil
import struct
import xml.etree.ElementTree as ET
from pathlib import Path

BASE = Path(__file__).resolve().parent
SOURCE = BASE / "rf-dynamic-slots"
DEST = BASE / "rf-dynamic-tall-blocker"
HEIGHT_SCALE = 2.4 / 1.8


def main():
    if DEST.exists():
        raise SystemExit("Destination exists; refusing to overwrite: %s" % DEST)
    shutil.copytree(SOURCE, DEST)
    mesh = DEST / "meshes/car_tall.ply"
    source_mesh = DEST / "meshes/car_local.ply"
    with source_mesh.open("rb") as stream:
        header = bytearray()
        while True:
            line = stream.readline()
            if not line:
                raise ValueError("Truncated PLY header")
            header.extend(line)
            if line.strip() == b"end_header":
                break
        text = header.decode("ascii")
        if "element vertex 12\n" not in text or "element face 20\n" not in text:
            raise ValueError("Unexpected diagnostic vehicle mesh layout")
        vertices = [struct.unpack("<5f", stream.read(20)) for _ in range(12)]
        faces = stream.read(20 * 13)
        if len(faces) != 20 * 13 or stream.read(1):
            raise ValueError("Unexpected diagnostic mesh size")
    with mesh.open("xb") as stream:
        stream.write(header)
        for x, y, z, s, t in vertices:
            stream.write(struct.pack("<5f", x, y, z * HEIGHT_SCALE, s, t))
        stream.write(faces)
    scene_path = DEST / "scene.xml"
    tree = ET.parse(scene_path)
    car3 = tree.getroot().find("shape[@id='mesh-car_3']")
    if car3 is None:
        raise ValueError("Missing dynamic slot 3")
    car3.find("string[@name='filename']").set("value", "meshes/car_tall.ply")
    tree.write(scene_path, encoding="utf-8", xml_declaration=True)
    manifest_path = DEST / "manifest.json"
    manifest = json.loads(manifest_path.read_text())
    manifest.update({"diagnostic_variant": "only slot 3 scaled vertically to 2.4 m body height",
                     "height_scale": HEIGHT_SCALE,
                     "intended_use": "prove dynamic geometry causes LOS blockage; not calibrated"})
    manifest_path.write_text(json.dumps(manifest, indent=2) + "\n")
    print("Created separate diagnostic scene:", scene_path, flush=True)
    print("Only slot 3 has 2.4 m height; static Town06 and standard car proxy unchanged.", flush=True)
    print("TOWN06_TALL_BLOCKER_SCENE_READY", flush=True)


if __name__ == "__main__":
    main()
