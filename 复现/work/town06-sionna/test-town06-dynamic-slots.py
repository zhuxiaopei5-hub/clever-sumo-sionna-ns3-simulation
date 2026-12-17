"""Verify multiple XML-predeclared vehicle meshes can be moved in Sionna 1.0.1."""
import fcntl
import json
import time
from pathlib import Path

import numpy as np
import mitsuba as mi

mi.set_variant("llvm_ad_mono_polarized")

import drjit as dr
from sionna.rt import load_scene, PlanarArray, Transmitter, Receiver, PathSolver

LOCK = open("/tmp/town06-dynamic-slots.lock", "a")
try:
    fcntl.flock(LOCK, fcntl.LOCK_EX | fcntl.LOCK_NB)
except BlockingIOError:
    raise SystemExit("Town06 动态车辆槽位测试正在运行；请勿重复启动")

for flag in ("SymbolicLoops", "SymbolicConditionals", "SymbolicCalls"):
    dr.set_flag(getattr(dr.JitFlag, flag), False)

base = Path("/workspace/town06-sionna")
scene_file = base / "rf-dynamic-slots/scene.xml"
manifest = json.loads((base / "rf-dynamic-slots/manifest.json").read_text())
roads = json.loads((base / "town06-carla-road-points.json").read_text())
output = Path("/workspace/results/town06-dynamic-slots-result.json")
if not scene_file.is_file():
    raise SystemExit("动态槽位场景不存在；先运行 prepare-town06-dynamic-slots.py")

def road_point(s):
    found = [p for p in roads if p["road_id"] == 3 and p["lane_id"] == 3
             and abs(p["s"] - s) < 1e-5]
    if len(found) != 1:
        raise RuntimeError("无法找到 Town06 road=3/lane=3 的参考点")
    p = found[0]
    return np.array([p["x"], -p["y"], p["z"] + 1.5], dtype=float)

tx, rx = road_point(10.0), road_point(20.0)
direction = rx[:2] - tx[:2]
distance = float(np.linalg.norm(direction))
direction /= distance
yaw = float(np.arctan2(direction[1], direction[0]))
center = (tx + rx) / 2
ground_center = center.copy()
ground_center[2] -= 0.6  # TX/RX are at 1.5 m; vehicle mesh center is at 0.9 m.
offset = 8.0 * np.array([-direction[1], direction[0]])
aside_position = (ground_center + np.array([offset[0], offset[1], 0.0])).tolist()

print("加载 Town06 + 20 个 XML 预声明车辆槽位……", flush=True)
start = time.time()
scene = load_scene(filename=str(scene_file), merge_shapes=False)
print("场景加载完成：%.2f 秒；对象数：%d" %
      (time.time() - start, len(scene.objects)), flush=True)
print("场景车辆对象示例：", [n for n in scene.objects if "car_" in n][:8], flush=True)

cars = []
for slot in range(1, manifest["slot_count"] + 1):
    car = scene.get("car_%d" % slot)
    if car is None:
        car = scene.get("mesh-car_%d" % slot)
    if car is None:
        raise RuntimeError("XML 车辆槽位不可访问：car_%d; keys=%s" %
                           (slot, list(scene.objects.keys())[:30]))
    cars.append(car)
    # Keep unused slots outside Town06 until a live vehicle claims them.
    car.position = [10000.0 + 10.0 * slot, 10000.0, 1000.0]
    car.orientation = [0.0, 0.0, 0.0]

scene.frequency = 5.89e9
scene.bandwidth = 10e6
scene.tx_array = PlanarArray(num_rows=1, num_cols=1, vertical_spacing=0.5,
                             horizontal_spacing=0.5, pattern="iso", polarization="V")
scene.rx_array = PlanarArray(num_rows=1, num_cols=1, vertical_spacing=0.5,
                             horizontal_spacing=0.5, pattern="iso", polarization="V")
scene.add(Transmitter(name="dynamic_slots_tx", position=tx.tolist()))
scene.add(Receiver(name="dynamic_slots_rx", position=rx.tolist()))
solver = PathSolver()

def los_count():
    paths = solver(scene=scene, max_depth=0, los=True,
                   specular_reflection=False, diffuse_reflection=False,
                   refraction=False, max_num_paths_per_src=1000,
                   samples_per_src=1000, synthetic_array=True, seed=42)
    return int(np.asarray(paths.valid, dtype=bool).sum())

baseline = los_count()
cars[0].position = ground_center.tolist()
cars[0].orientation = [yaw, 0.0, 0.0]
slot1_blocked = los_count()
cars[0].position = aside_position
cars[1].position = ground_center.tolist()
cars[1].orientation = [yaw, 0.0, 0.0]
slot2_blocked = los_count()
cars[1].position = aside_position
restored = los_count()

print("空槽位基线直射数：", baseline, flush=True)
print("slot 1 占据链路后的直射数：", slot1_blocked, flush=True)
print("slot 2 占据链路后的直射数：", slot2_blocked, flush=True)
print("两槽位移出链路后的直射数：", restored, flush=True)
result = {
    "scene": str(scene_file), "slot_count": len(cars),
    "test_scope": "XML-predeclared car meshes, moved with SceneObject.position/orientation",
    "vehicle_mesh_is_calibrated": False,
    "distance_m": distance, "vehicle_yaw_rad": yaw,
    "los_count_empty_slots": baseline,
    "los_count_slot1_blocking": slot1_blocked,
    "los_count_slot2_blocking": slot2_blocked,
    "los_count_after_both_moved_away": restored,
}
output.parent.mkdir(parents=True, exist_ok=True)
output.write_text(json.dumps(result, indent=2) + "\n")
print("结果文件：", output, flush=True)
if (baseline <= 0 or slot1_blocked != 0 or slot2_blocked != 0 or restored <= 0):
    raise RuntimeError("预声明车辆槽位的移动/遮挡对照未通过")
print("TOWN06_DYNAMIC_SLOTS_OK", flush=True)
