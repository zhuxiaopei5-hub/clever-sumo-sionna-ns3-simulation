"""Measure roof clearance for the uncalibrated Town06 low-poly car proxy.

The proxy roof is 1.8 m above the road. This checks whether radio antennas at
different heights have direct LOS when the TX/RX vehicle bodies are present.
"""
import fcntl
import json
from pathlib import Path

import mitsuba as mi
import numpy as np

mi.set_variant("llvm_ad_mono_polarized")
import drjit as dr
from sionna.rt import load_scene, PathSolver, PlanarArray, Receiver, Transmitter

BASE = Path(__file__).resolve().parent
SCENE = BASE / "rf-dynamic-slots/scene.xml"
OUTPUT = Path("/workspace/results/town06-antenna-clearance-result.json")
LOCK = open("/tmp/town06-antenna-clearance.lock", "a")
try:
    fcntl.flock(LOCK, fcntl.LOCK_EX | fcntl.LOCK_NB)
except BlockingIOError:
    raise SystemExit("Town06 antenna clearance test is already running")
for name in ("SymbolicLoops", "SymbolicConditionals", "SymbolicCalls"):
    dr.set_flag(getattr(dr.JitFlag, name), False)

roads = json.loads((BASE / "town06-carla-road-points.json").read_text())


def road_point(s):
    matches = [p for p in roads if p["road_id"] == 3 and p["lane_id"] == 3
               and abs(p["s"] - s) < 1e-5]
    if len(matches) != 1:
        raise RuntimeError("Missing unique Town06 waypoint s=%s" % s)
    p = matches[0]
    return np.array([p["x"], -p["y"], p["z"]], dtype=float)


tx_ground, rx_ground = road_point(10.0), road_point(20.0)
mid_ground = (tx_ground + rx_ground) / 2
direction = rx_ground[:2] - tx_ground[:2]
direction /= np.linalg.norm(direction)
yaw = float(np.arctan2(direction[1], direction[0]))
side = 8.0 * np.array([-direction[1], direction[0], 0.0])

print("加载 Town06 + 车辆槽位……", flush=True)
scene = load_scene(filename=str(SCENE), merge_shapes=False)
cars = []
for slot in range(1, 21):
    car = scene.get("car_%d" % slot)
    if car is None:
        car = scene.get("mesh-car_%d" % slot)
    if car is None:
        raise RuntimeError("Missing vehicle slot %d" % slot)
    car.position = [10000.0 + slot * 10.0, 10000.0, 1000.0]
    car.orientation = [0.0, 0.0, 0.0]
    cars.append(car)

def place(car, ground):
    car.position = (ground + [0.0, 0.0, 0.9]).tolist()
    car.orientation = [yaw, 0.0, 0.0]

place(cars[0], tx_ground)
place(cars[1], rx_ground)
scene.frequency = 5.89e9
scene.bandwidth = 10e6
scene.tx_array = PlanarArray(num_rows=1, num_cols=1, vertical_spacing=0.5,
                             horizontal_spacing=0.5, pattern="iso", polarization="V")
scene.rx_array = PlanarArray(num_rows=1, num_cols=1, vertical_spacing=0.5,
                             horizontal_spacing=0.5, pattern="iso", polarization="V")
tx = Transmitter(name="clearance_tx", position=(tx_ground + [0, 0, 1.5]).tolist())
rx = Receiver(name="clearance_rx", position=(rx_ground + [0, 0, 1.5]).tolist())
scene.add(tx)
scene.add(rx)
solver = PathSolver()


def los_count():
    paths = solver(scene=scene, max_depth=0, los=True,
                   specular_reflection=False, diffuse_reflection=False,
                   refraction=False, max_num_paths_per_src=1000,
                   samples_per_src=1000, synthetic_array=True, seed=42)
    return int(np.asarray(paths.valid, dtype=bool).sum())


cases = []
for height in (1.5, 1.8, 1.85, 1.9, 2.0):
    tx.position = (tx_ground + [0, 0, height]).tolist()
    rx.position = (rx_ground + [0, 0, height]).tolist()
    clear = los_count()
    place(cars[2], mid_ground)
    blocked = los_count()
    cars[2].position = (mid_ground + side + [0, 0, 0.9]).tolist()
    restored = los_count()
    row = {"antenna_height_m": height, "endpoint_bodies_los": clear,
           "with_midpoint_car_los": blocked,
           "midpoint_car_aside_los": restored}
    cases.append(row)
    print("高度 %.2f m：自身车身=%d，加入中间车辆=%d，中间车辆移开=%d" %
          (height, clear, blocked, restored), flush=True)

OUTPUT.parent.mkdir(parents=True, exist_ok=True)
OUTPUT.write_text(json.dumps({
    "scene": str(SCENE), "proxy_roof_height_m": 1.8,
    "antenna_reference": "CARLA ground z + listed height",
    "cases": cases,
}, indent=2) + "\n")
print("结果文件：", OUTPUT, flush=True)
print("TOWN06_ANTENNA_CLEARANCE_DONE", flush=True)
