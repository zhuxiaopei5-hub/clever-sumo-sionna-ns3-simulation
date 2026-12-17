"""Check whether a project-native low-poly car proxy blocks a Town06 LOS link."""
import fcntl
import json
import time
from pathlib import Path

import numpy as np
import mitsuba as mi

mi.set_variant("llvm_ad_mono_polarized")

import drjit as dr
from sionna.rt import load_scene, PlanarArray, Transmitter, Receiver, PathSolver


LOCK = open("/tmp/town06-car-blocker-test.lock", "a")
try:
    fcntl.flock(LOCK, fcntl.LOCK_EX | fcntl.LOCK_NB)
except BlockingIOError:
    raise SystemExit("单车遮挡测试已在运行；请勿重复启动")

for name in ("SymbolicLoops", "SymbolicConditionals", "SymbolicCalls"):
    dr.set_flag(getattr(dr.JitFlag, name), False)

scene_file = Path("/workspace/town06-sionna/rf-car-blocker-test/scene.xml")
manifest_file = scene_file.with_name("manifest.json")
output = Path("/workspace/results/town06-car-blocker-result.json")
if not scene_file.is_file() or not manifest_file.is_file():
    raise SystemExit("隔离测试场景不存在；先运行 prepare-car-blocker-test.py")
manifest = json.loads(manifest_file.read_text())

print("正在加载含 Town06 静态环境和单辆代理车的场景，请等待……", flush=True)
start = time.time()
scene = load_scene(filename=str(scene_file), merge_shapes=False)
print("场景加载完成，耗时 %.2f 秒；场景对象数：%d" %
      (time.time() - start, len(scene.objects)), flush=True)

scene.frequency = 5.89e9
scene.bandwidth = 10e6
scene.tx_array = PlanarArray(
    num_rows=1, num_cols=1, vertical_spacing=0.5, horizontal_spacing=0.5,
    pattern="iso", polarization="V"
)
scene.rx_array = PlanarArray(
    num_rows=1, num_cols=1, vertical_spacing=0.5, horizontal_spacing=0.5,
    pattern="iso", polarization="V"
)
scene.add(Transmitter(name="blocker_test_tx", position=manifest["tx_m"]))
scene.add(Receiver(name="blocker_test_rx", position=manifest["rx_m"]))

print("TX:", manifest["tx_m"], flush=True)
print("RX:", manifest["rx_m"], flush=True)
print("代理车中心：", manifest["vehicle_center_m"], flush=True)
distance = float(np.linalg.norm(np.asarray(manifest["rx_m"]) -
                                np.asarray(manifest["tx_m"])))
print("天线间距：%.3f m；仅计算直射路径，反射已关闭" % distance, flush=True)
start = time.time()
paths = PathSolver()(
    scene=scene,
    max_depth=0,
    los=True,
    specular_reflection=False,
    diffuse_reflection=False,
    refraction=False,
    max_num_paths_per_src=1000,
    samples_per_src=1000,
    synthetic_array=True,
    seed=42,
)
paths.normalize_delays = False
valid = np.asarray(paths.valid, dtype=bool).reshape(-1)
delays = np.asarray(paths.tau, dtype=float).reshape(-1)
if valid.size != delays.size:
    raise RuntimeError("路径有效标志和时延数组大小不一致")
valid_delays = delays[valid]
elapsed = time.time() - start
print("射线求解耗时：%.3f 秒" % elapsed, flush=True)
print("有效直射路径数：%d" % valid_delays.size, flush=True)
if valid_delays.size:
    print("有效路径时延(ns)：", (valid_delays * 1e9).tolist(), flush=True)
else:
    print("代理车辆遮挡了 TX-RX 直射链路", flush=True)

result = {
    "scene": str(scene_file),
    "test_scope": "static Town06 plus one fixed VaN3Twin low-poly car proxy",
    "dynamic_vehicle_motion": False,
    "vehicle_mesh_is_calibrated": False,
    "tx_m": manifest["tx_m"],
    "rx_m": manifest["rx_m"],
    "vehicle_center_m": manifest["vehicle_center_m"],
    "distance_m": distance,
    "max_depth": 0,
    "los_enabled": True,
    "valid_los_count": int(valid_delays.size),
    "valid_los_delays_ns": (valid_delays * 1e9).tolist(),
    "solver_seconds": elapsed,
}
output.parent.mkdir(parents=True, exist_ok=True)
output.write_text(json.dumps(result, indent=2) + "\n")
print("结果文件：", output, flush=True)
if valid_delays.size:
    raise RuntimeError("链路仍有有效直射路径；遮挡代理位置/坐标需要校准")
print("TOWN06_CAR_BLOCKER_OK", flush=True)
