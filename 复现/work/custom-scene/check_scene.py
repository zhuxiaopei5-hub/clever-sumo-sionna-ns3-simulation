#!/usr/bin/env python3
"""Check that a project's scene, SUMO network and vehicles fit together, without ns-3.

Usage: check_scene.py <project-dir> [--altitude 1.8] [--antenna 1.05] [--depth 3]
Exit code 1 means at least one FAIL line was printed.
"""
import argparse
import sys
import xml.etree.ElementTree as ET
from pathlib import Path

import numpy as np

from common import dr, mi, read_vehicles
from sionna.rt import PathSolver, PlanarArray, Receiver, Transmitter, load_scene

failed = False


def report(ok, message):
    global failed
    failed |= not ok
    print(("ok   " if ok else "FAIL ") + message)


def lane_points(net_path, step=5.0):
    points = []
    for edge in ET.parse(net_path).getroot().iter("edge"):
        if edge.get("function") == "internal":
            continue
        for lane in edge.iter("lane"):
            xy = np.array([[float(v) for v in p.split(",")[:2]] for p in lane.get("shape").split()])
            length = np.r_[0, np.cumsum(np.linalg.norm(np.diff(xy, axis=0), axis=1))]
            s = np.arange(0, length[-1], step)
            points.append(np.c_[np.interp(s, length, xy[:, 0]), np.interp(s, length, xy[:, 1])])
    return np.vstack(points)


def clearance(scene, xy, z, direction):
    n = len(xy)
    ray = mi.Ray3f(o=mi.Point3f(mi.Float(xy[:, 0]), mi.Float(xy[:, 1]), mi.Float(np.full(n, z))),
                   d=mi.Vector3f(0, 0, direction))
    t = scene.mi_scene.ray_intersect(ray).t
    return np.array(t)


def extent(obj):
    box = obj.mi_shape.bbox()
    return np.array(box.min), np.array(box.max)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("project", type=Path)
    parser.add_argument("--altitude", type=float, default=1.8, help="node and antenna height")
    parser.add_argument("--antenna", type=float, default=1.05, help="antenna height above the mesh centre")
    parser.add_argument("--depth", type=int, default=3)
    args = parser.parse_args()

    vehicles = read_vehicles(args.project / "sumo/cars.rou.xml")
    scene = load_scene(str(args.project / "sionna/scene.xml"), merge_shapes_exclude_regex="car")
    print(f"objects={len(scene.objects)} materials={sorted(scene.radio_materials)}")

    missing = [v for v in vehicles if scene.get(f"car_{v}") is None]
    report(not missing, f"every veh<N> has a car_<N> mesh (missing: {missing})")
    if missing:
        sys.exit(1)

    tops = []
    for vid in vehicles:
        low, high = extent(scene.get(f"car_{vid}"))
        size = high - low
        report(1.0 < size[0] < 25 and size[0] >= size[1],
               f"car_{vid} long axis on X, size {[round(float(v), 2) for v in size]}")
        tops.append(size[2])
    height = max(tops)

    net_path = args.project / "sumo/map.net.xml"
    location = ET.parse(net_path).getroot().find("location")
    report(location.get("projParameter", "!") != "!",
           "net has a projection (without one, distances are wrong and PRR is 0)")
    points = lane_points(net_path)
    scene_low = np.array(scene.mi_scene.bbox().min)
    scene_high = np.array(scene.mi_scene.bbox().max)
    print(f"road x {points[:, 0].min():.1f}..{points[:, 0].max():.1f}, "
          f"y {points[:, 1].min():.1f}..{points[:, 1].max():.1f}; "
          f"scene x {scene_low[0]:.1f}..{scene_high[0]:.1f}, y {scene_low[1]:.1f}..{scene_high[1]:.1f}")

    antenna_z = args.altitude
    mesh_z = args.altitude - args.antenna
    down = clearance(scene, points, antenna_z, -1)
    up = clearance(scene, points, antenna_z, 1)
    ground = np.abs(down - antenna_z) < 0.5
    report(ground.mean() > 0.99, f"road samples on the ground at z=0: {ground.mean():.1%} of {len(points)}")
    clear = up > 100
    report(clear.mean() > 0.95, f"road samples with open sky above the antenna: {clear.mean():.1%}")

    # Same formula and order as the server's LOC_UPDATE handler.
    first, second = scene.get("car_1"), scene.get(f"car_{max(vehicles)}")
    a = points[len(points) // 3]
    b = points[np.argmin(np.abs(np.linalg.norm(points - a, axis=1) - 25.0))]
    first.position = [float(a[0]), float(a[1]), mesh_z]
    first.orientation = [((360 - 0) % 360 + 90) * np.pi / 180, 0, 0]
    second.position = [float(b[0]), float(b[1]), mesh_z]
    dr.eval()
    low, high = extent(first)
    print(f"car_1 after a move at SUMO angle 0: x {low[0]:.2f}..{high[0]:.2f}, "
          f"y {low[1]:.2f}..{high[1]:.2f}, z {low[2]:.2f}..{high[2]:.2f}")
    report(abs(low[2]) < 0.05, f"wheels on the ground (lowest point z={low[2]:.2f} m)")
    report(high[1] - low[1] > high[0] - low[0], "SUMO angle 0 (north) points the long axis along Y")
    report(antenna_z >= high[2],
           f"antenna at {antenna_z:.2f} m is not inside the {height:.2f} m body")

    scene.tx_array = scene.rx_array = PlanarArray(num_rows=1, num_cols=1, pattern="iso", polarization="V")
    scene.add(Transmitter("tx", position=[float(a[0]), float(a[1]), antenna_z]))
    scene.add(Receiver("rx", position=[float(b[0]), float(b[1]), antenna_z]))
    paths = PathSolver()(scene=scene, max_depth=args.depth, max_num_paths_per_src=10000,
                         samples_per_src=10000, los=True, specular_reflection=True,
                         diffuse_reflection=True, refraction=True, synthetic_array=True, seed=42)
    valid = paths.valid.numpy().astype(bool)
    types = paths.interactions.numpy()
    report(valid.sum() > 0, f"ray tracing between two road points 25 m apart: {int(valid.sum())} paths")
    # A LOS path has no interaction, so its first slot is NONE. Later NONE slots are only padding.
    print(f"LOS present: {bool(np.any(types[0][valid] == 0))}")
    sys.exit(1 if failed else 0)


if __name__ == "__main__":
    main()
