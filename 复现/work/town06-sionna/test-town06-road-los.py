# Prevent accidentally launching this particular test twice.
import fcntl
_run_lock = open("/tmp/town06-road-los.lock", "a")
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
print("开始计算 10 米直射路径……", flush=True)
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
    seed=42
)
paths.normalize_delays = False

valid = np.asarray(paths.valid, dtype=bool).reshape(-1)
delays = np.asarray(paths.tau, dtype=float).reshape(-1)
if valid.size != delays.size:
    raise RuntimeError("路径有效标记与时延数组大小不一致")

delays = delays[valid]
if delays.size == 0:
    raise RuntimeError("没有找到有效直射路径")

shortest = float(delays.min())
print("计算耗时：%.2f 秒" % (time.time() - start), flush=True)
print("有效路径数：", delays.size, flush=True)
print("最短传播时延：%.3f ns" % (shortest * 1e9), flush=True)
print("理论传播时延：%.3f ns" % (distance_m / 299792458 * 1e9), flush=True)

if not np.isclose(shortest, distance_m / 299792458, rtol=0, atol=1e-10):
    raise RuntimeError("传播时延与 10 米理论值不符")

print("TOWN06_ROAD_LOS_OK", flush=True)
