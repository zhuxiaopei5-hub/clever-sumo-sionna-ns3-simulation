#!/usr/bin/env python3
"""Build a Sionna scene.xml from static meshes and vehicle templates.

Usage: make_scene.py <project-dir> --default car.ply [--type Truck=truck.ply ...] [--yaw DEG]
Reads  <project>/sumo/cars.rou.xml and <project>/static/<name>-itu_<material>.ply
Writes <project>/sionna/scene.xml and <project>/sionna/meshes/
Templates must be in metres with Z up. --yaw rotates them so the front faces +X.
"""
import argparse
import re
import shutil
from pathlib import Path

from common import mi, read_vehicles
from sionna.rt.radio_materials.itu import ITU_MATERIALS_PROPERTIES

PARK_Z = -10.0  # Vehicles wait below the ground until their first location update.
FREQUENCY_GHZ = 5.89


def check_material(material):
    ranges = ITU_MATERIALS_PROPERTIES.get(material)
    if ranges is None:
        raise SystemExit(f"unknown ITU material: {material}")
    if not any(low <= FREQUENCY_GHZ <= high for low, high in ranges):
        raise SystemExit(f"ITU material {material} is not defined at {FREQUENCY_GHZ} GHz")


def shape(name, material):
    return (f'  <shape type="ply" id="mesh-{name}" name="mesh-{name}">\n'
            f'    <string name="filename" value="meshes/{name}.ply"/>\n'
            f'    <boolean name="face_normals" value="true"/>\n'
            f'    <ref id="mat-itu_{material}" name="bsdf"/>\n  </shape>\n')


def write_vehicle(template, yaw, path):
    """Rotate about the bounding-box centre, then park the box centre at PARK_Z."""
    T = mi.ScalarTransform4f
    box = mi.load_dict({"type": "ply", "filename": str(template)}).bbox()
    centre = (box.min + box.max) * 0.5
    to_world = (T().translate([0, 0, PARK_Z]) @ T().rotate([0, 0, 1], yaw)
                @ T().translate([-centre[0], -centre[1], -centre[2]]))
    mesh = mi.load_dict({"type": "ply", "filename": str(template), "to_world": to_world})
    mesh.write_ply(str(path))
    box = mesh.bbox()
    return [round(float(box.max[i] - box.min[i]), 2) for i in range(3)]


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("project", type=Path)
    parser.add_argument("--default", type=Path, required=True)
    parser.add_argument("--type", action="append", default=[], help="vType=template.ply")
    parser.add_argument("--yaw", type=float, default=0.0)
    args = parser.parse_args()

    templates = dict(item.split("=", 1) for item in args.type)
    vehicles = read_vehicles(args.project / "sumo/cars.rou.xml")
    out = args.project / "sionna"
    meshes = out / "meshes"
    if out.exists():
        shutil.rmtree(out)
    meshes.mkdir(parents=True)

    shapes, materials = [], {"metal"}
    for path in sorted((args.project / "static").glob("*.ply")):
        match = re.fullmatch(r"(.+)-itu_(\w+)", path.stem)
        if not match:
            raise SystemExit(f"static mesh must be named <name>-itu_<material>.ply: {path.name}")
        if "car" in path.stem:
            raise SystemExit(f"'car' in a static name keeps it out of mesh merging: {path.name}")
        check_material(match[2])
        materials.add(match[2])
        shutil.copy(path, meshes / path.name)
        shapes.append(shape(path.stem, match[2]))
    if not shapes:
        raise SystemExit("no static meshes found")

    for vid, vtype in sorted(vehicles.items()):
        template = Path(templates.get(vtype, args.default))
        size = write_vehicle(template, args.yaw, meshes / f"car_{vid}.ply")
        shapes.append(shape(f"car_{vid}", "metal"))
        print(f"car_{vid}: type={vtype} template={template.name} LxWxH={size}")

    bsdfs = "".join(f'  <bsdf type="diffuse" id="mat-itu_{m}" name="mat-itu_{m}"/>\n'
                    for m in sorted(materials))
    (out / "scene.xml").write_text(f'<scene version="2.1.0">\n{bsdfs}{"".join(shapes)}</scene>\n')
    print(f"wrote {out / 'scene.xml'}: {len(shapes) - len(vehicles)} static, {len(vehicles)} vehicles")


if __name__ == "__main__":
    main()
