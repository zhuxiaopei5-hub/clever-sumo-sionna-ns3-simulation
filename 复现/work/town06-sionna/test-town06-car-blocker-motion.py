"""Test live Sionna object translation against a fixed Town06 LOS link."""
import fcntl
import json
import time
from pathlib import Path

import numpy as np
import mitsuba as mi

mi.set_variant("llvm_ad_mono_polarized")

import drjit as dr
from sionna.rt import load_scene, PlanarArray, Transmitter, Receiver, PathSolver


LOCK = open("/tmp/town06-car-blocker-motion.lock", "a")
try:
    fcntl.flock(LOCK, fcntl.LOCK_EX | fcntl.LOCK_NB)
except BlockingIOError:
    raise SystemExit("车辆移动遮挡测试已在运行；请勿重复启动")

for name in ("SymbolicLoops", "SymbolicConditionals", "SymbolicCalls"):
    dr.set_flag(getattr(dr.JitFlag, name), False)

scene_file = Path("/workspace/town06-sionna/rf-car-blocker-test/scene.xml")
manifest_file = scene_file.with_name("manifest.json")
output = Path("/workspace/results/town06-car-blocker-motion-result.json")
if not scene_file.is_file() or not manifest_file.is_file():
    raise SystemExit("隔离测试场景不存在；先运行 prepare-car-blocker-test.py")
manifest = json.loads(manifest_file.read_text())

print("加载含单辆代理车的 Town06 场景……", flush=True)
started = time.time()
scene = load_scene(filename=str(scene_file), merge_shapes=False)
print("场景加载完成：%.2f 秒；对象数：%d" %
      (time.time() - started, len(scene.objects)), flush=True)
names = list(scene.objects.keys())
print("场景对象名：", names, flush=True)
car = None
for name in ("mesh-car_blocker", "car_blocker"):
    car = scene.get(name)
    if car is not None:
        break
if car is None:
    raise RuntimeError("无法按 mesh-car_blocker/car_blocker 找到车辆几何")

scene.frequency = 5.89e9
scene.bandwidth = 10e6
scene.tx_array = PlanarArray(num_rows=1, num_cols=1, vertical_spacing=0.5,
                             horizontal_spacing=0.5, pattern="iso", polarization="V")
scene.rx_array = PlanarArray(num_rows=1, num_cols=1, vertical_spacing=0.5,
                             horizontal_spacing=0.5, pattern="iso", polarization="V")
scene.add(Transmitter(name="motion_test_tx", position=manifest["tx_m"]))
scene.add(Receiver(name="motion_test_rx", position=manifest["rx_m"]))

solver = PathSolver()
def los_count():
    paths = solver(scene=scene, max_depth=0, los=True,
                   specular_reflection=False, diffuse_reflection=False,
                   refraction=False, max_num_paths_per_src=1000,
                   samples_per_src=1000, synthetic_array=True, seed=42)
    return int(np.asarray(paths.valid, dtype=bool).sum())

blocked_count = los_count()
print("车辆位于链路上：有效直射路径数=%d" % blocked_count, flush=True)
if blocked_count != 0:
    raise RuntimeError("初始遮挡状态与已验证结果不一致")

tx, rx = np.asarray(manifest["tx_m"], dtype=float), np.asarray(manifest["rx_m"], dtype=float)
direction = rx[:2] - tx[:2]
direction /= np.linalg.norm(direction)
perpendicular = np.array([-direction[1], direction[0]])
offset = 8.0 * perpendicular
print("沿车道侧向移动代理车 %.1f m：平面位移=(%.3f, %.3f)" %
      (8.0, offset[0], offset[1]), flush=True)
car.position = [float(offset[0]), float(offset[1]), 0.0]
moved_count = los_count()
print("车辆移出链路后：有效直射路径数=%d" % moved_count, flush=True)

result = {
    "scene": str(scene_file),
    "test_scope": "one fixed low-poly car proxy translated in a static Town06 scene",
    "dynamic_vehicle_motion": "single position update; no CARLA/UDP loop",
    "tx_m": manifest["tx_m"], "rx_m": manifest["rx_m"],
    "proxy_shift_m": [float(offset[0]), float(offset[1]), 0.0],
    "los_count_before_move": blocked_count,
    "los_count_after_move": moved_count,
    "vehicle_mesh_is_calibrated": False,
}
output.parent.mkdir(parents=True, exist_ok=True)
output.write_text(json.dumps(result, indent=2) + "\n")
print("结果文件：", output, flush=True)
if moved_count <= 0:
    raise RuntimeError("移动后未恢复直射路径；需检查 Sionna 对象变换是否生效")
print("TOWN06_CAR_BLOCKER_MOTION_OK", flush=True)
