"""Check whether endpoint car proxies occlude their own 1.5 m antennas.

This isolates a geometry prerequisite before using dynamic slots in the live
CARLA/OpenCDA/ns-3/Sionna service. It does not connect to those processes.
"""
import fcntl
import json
import time
from pathlib import Path

import mitsuba as mi
import numpy as np

mi.set_variant("llvm_ad_mono_polarized")
import drjit as dr
from sionna.rt import load_scene, PathSolver, PlanarArray, Receiver, Transmitter


BASE = Path(__file__).resolve().parent
SCENE = BASE / "rf-dynamic-slots/scene.xml"
OUTPUT = Path("/workspace/results/town06-endpoint-cars-result.json")
LOCK = open("/tmp/town06-endpoint-cars.lock", "a")
try:
    fcntl.flock(LOCK, fcntl.LOCK_EX | fcntl.LOCK_NB)
except BlockingIOError:
    raise SystemExit("Town06 endpoint-car test is already running")

for flag in ("SymbolicLoops", "SymbolicConditionals", "SymbolicCalls"):
    dr.set_flag(getattr(dr.JitFlag, flag), False)

roads = json.loads((BASE / "town06-carla-road-points.json").read_text())


def point(s):
    found = [p for p in roads if p["road_id"] == 3 and p["lane_id"] == 3
             and abs(p["s"] - s) < 1e-5]
    if len(found) != 1:
        raise RuntimeError("Missing unique Town06 road=3 lane=3 s=%s" % s)
    p = found[0]
    return np.array([p["x"], -p["y"], p["z"]], dtype=float)


tx_ground, rx_ground = point(10.0), point(20.0)
direction = rx_ground[:2] - tx_ground[:2]
direction /= np.linalg.norm(direction)
yaw = float(np.arctan2(direction[1], direction[0]))
side = 8.0 * np.array([-direction[1], direction[0], 0.0])

print("加载 Town06 和 20 个车辆槽位……", flush=True)
started = time.time()
scene = load_scene(filename=str(SCENE), merge_shapes=False)
print("场景加载完成：%.2f 秒；对象数：%d" %
      (time.time() - started, len(scene.objects)), flush=True)
cars = []
for slot in range(1, 21):
    car = scene.get("car_%d" % slot) or scene.get("mesh-car_%d" % slot)
    if car is None:
        raise RuntimeError("Missing predeclared vehicle slot %d" % slot)
    car.position = [10000.0 + 10.0 * slot, 10000.0, 1000.0]
    car.orientation = [0.0, 0.0, 0.0]
    cars.append(car)

scene.frequency = 5.89e9
scene.bandwidth = 10e6
scene.tx_array = PlanarArray(num_rows=1, num_cols=1, vertical_spacing=0.5,
                             horizontal_spacing=0.5, pattern="iso", polarization="V")
scene.rx_array = PlanarArray(num_rows=1, num_cols=1, vertical_spacing=0.5,
                             horizontal_spacing=0.5, pattern="iso", polarization="V")
scene.add(Transmitter(name="endpoint_tx", position=(tx_ground + [0, 0, 1.5]).tolist()))
scene.add(Receiver(name="endpoint_rx", position=(rx_ground + [0, 0, 1.5]).tolist()))
solver = PathSolver()


def los_count():
    paths = solver(scene=scene, max_depth=0, los=True,
                   specular_reflection=False, diffuse_reflection=False,
                   refraction=False, max_num_paths_per_src=1000,
                   samples_per_src=1000, synthetic_array=True, seed=42)
    return int(np.asarray(paths.valid, dtype=bool).sum())


def place(car, ground):
    car.position = (ground + [0, 0, 0.9]).tolist()
    car.orientation = [yaw, 0.0, 0.0]


empty = los_count()
place(cars[0], tx_ground)
tx_own = los_count()
place(cars[1], rx_ground)
both_own = los_count()
place(cars[2], (tx_ground + rx_ground) / 2)
with_blocker = los_count()
cars[2].position = ((tx_ground + rx_ground) / 2 + side + [0, 0, 0.9]).tolist()
restored = los_count()

results = {
    "scene": str(SCENE),
    "antenna_height_above_carla_ground_m": 1.5,
    "proxy_mesh_center_height_above_carla_ground_m": 0.9,
    "empty_los": empty,
    "tx_body_only_los": tx_own,
    "both_endpoint_bodies_los": both_own,
    "endpoint_bodies_and_midpoint_blocker_los": with_blocker,
    "endpoint_bodies_blocker_aside_los": restored,
}
OUTPUT.parent.mkdir(parents=True, exist_ok=True)
OUTPUT.write_text(json.dumps(results, indent=2) + "\n")
for key, value in results.items():
    if key.endswith("_los"):
        print("%s=%s" % (key, value), flush=True)
print("结果文件：", OUTPUT, flush=True)
print("TOWN06_ENDPOINT_CAR_CHECK_DONE", flush=True)
