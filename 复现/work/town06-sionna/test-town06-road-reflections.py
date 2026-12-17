# Prevent accidentally launching this particular test twice.
import fcntl
_run_lock = open("/tmp/town06-road-reflections.lock", "a")
try:
    fcntl.flock(_run_lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
except BlockingIOError:
    raise SystemExit("同一道路测试已在运行；请勿重复启动")

import time
import numpy as np
import mitsuba as mi

mi.set_variant("llvm_ad_mono_polarized")

import drjit as dr
from sionna.rt import load_scene, PlanarArray, Transmitter, Receiver, PathSolver

# 沿用此前通过验证的 CPU 兼容设置
for name in ("SymbolicLoops", "SymbolicConditionals", "SymbolicCalls"):
    dr.set_flag(getattr(dr.JitFlag, name), False)

print("正在加载预合并 Town06，请等待……", flush=True)
start = time.time()

scene = load_scene(
    filename="/workspace/town06-sionna/rf-merged/scene.xml",
    merge_shapes=False
)

print("场景加载完成，耗时 %.2f 秒" % (time.time() - start), flush=True)

object_count = len(scene.objects)
print("合并后场景对象数：", object_count, flush=True)
if object_count == 0 or object_count > 16:
    raise RuntimeError("几何合并未达到本次测试要求，已停止进入射线计算")


scene.frequency = 5.89e9
scene.bandwidth = 10e6
scene.tx_array = PlanarArray(
    num_rows=1, num_cols=1,
    vertical_spacing=0.5, horizontal_spacing=0.5,
    pattern="iso", polarization="V"
)
scene.rx_array = PlanarArray(
    num_rows=1, num_cols=1,
    vertical_spacing=0.5, horizontal_spacing=0.5,
    pattern="iso", polarization="V"
)

# 使用同一条车道的两个 CARLA 道路采样点；坐标单位为米。
import json
from pathlib import Path
records = json.loads(Path("/workspace/town06-sionna/town06-carla-road-points.json").read_text())
def road_point(s):
    candidates = [p for p in records if p["road_id"] == 3 and p["lane_id"] == 3
                  and abs(p["s"] - s) < 1e-5]
    if len(candidates) != 1:
        raise RuntimeError("未找到唯一的道路参考点")
    p = candidates[0]
    return [p["x"], -p["y"], p["z"] + 1.5]

tx_position = road_point(10.0)
rx_position = road_point(20.0)
distance_m = float(np.linalg.norm(np.array(rx_position) - np.array(tx_position)))
print("道路参考：road=3，lane=3，s=10/20 米", flush=True)
print("坐标映射：(x, y, z) -> (x, -y, z)，天线升高 1.5 米", flush=True)
print("实际天线间距：%.6f 米" % distance_m, flush=True)

scene.add(Transmitter(name="test_tx", position=tx_position))
scene.add(Receiver(name="test_rx", position=rx_position))

print("TX 坐标：", tx_position, flush=True)
print("RX 坐标：", rx_position, flush=True)
print("开始计算道路直射和一次镜面反射路径……", flush=True)
start = time.time()

paths = PathSolver()(
    scene=scene,
    max_depth=1,
    los=True,
    specular_reflection=True,
    diffuse_reflection=False,
    refraction=False,
    max_num_paths_per_src=10000,
    samples_per_src=10000,
    synthetic_array=True,
    seed=42
)
paths.normalize_delays = False

from sionna.rt.constants import InteractionType

valid = np.asarray(paths.valid, dtype=bool).reshape(-1)
all_delays = np.asarray(paths.tau, dtype=float).reshape(-1)
raw_interactions = np.asarray(paths.interactions, dtype=np.uint32)
print("交互数组形状：", raw_interactions.shape, flush=True)
if valid.size == 0 or valid.size != all_delays.size:
    raise RuntimeError("路径数组为空或大小不一致")
if raw_interactions.size % valid.size:
    raise RuntimeError("交互数组无法与单对单天线路径对应")

# The installed Sionna 1.0.1 places interaction depth on the first axis.
interaction_matrix = raw_interactions.reshape(-1, valid.size)[:, valid]
delays = all_delays[valid]
if delays.size == 0:
    raise RuntimeError("没有找到有效传播路径")
is_los = np.all(interaction_matrix == InteractionType.NONE, axis=0)
is_specular = np.any((interaction_matrix & InteractionType.SPECULAR) != 0, axis=0)

print("计算耗时：%.2f 秒" % (time.time() - start), flush=True)
print("有效路径数：", delays.size, flush=True)
print("直射路径数：", int(is_los.sum()), flush=True)
print("镜面反射路径数：", int(is_specular.sum()), flush=True)

records = []
for index in np.argsort(delays):
    kinds = [int(value) for value in interaction_matrix[:, index] if value != 0]
    label = "LOS" if is_los[index] else "SPECULAR" if is_specular[index] else "OTHER"
    records.append({"type": label, "delay_ns": float(delays[index] * 1e9),
                    "interactions": kinds})
for record in records[:20]:
    print("%s: %.3f ns, interactions=%s" % (
        record["type"], record["delay_ns"], record["interactions"]), flush=True)

output = Path("/workspace/results/town06-road-reflections-result.json")
output.parent.mkdir(parents=True, exist_ok=True)
output.write_text(json.dumps({
    "scene": "/workspace/town06-sionna/rf-merged/scene.xml",
    "material_scope": "uniform itu_concrete baseline; not calibrated materials",
    "tx_position": tx_position, "rx_position": rx_position,
    "distance_m": distance_m, "max_depth": 1, "samples_per_src": 10000,
    "paths": records,
}, indent=2) + "\n")
print("路径结果文件：", output, flush=True)

if not np.any(is_los):
    raise RuntimeError("本次未检出此前已验证的直射路径")
if not np.any(np.isclose(delays[is_los], distance_m / 299792458, rtol=0, atol=1e-10)):
    raise RuntimeError("直射时延与距离不符")
if not np.any(is_specular):
    raise RuntimeError("本次未检出有效镜面反射路径；结果已保存，尚未通过反射验证")
print("TOWN06_ROAD_REFLECTION_OK", flush=True)
