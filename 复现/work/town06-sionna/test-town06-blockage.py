# Prevent accidentally launching this particular test twice.
import fcntl
_run_lock = open("/tmp/town06-blockage.lock", "a")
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

# Probe real Town06 geometry with finite ray segments, before path solving.
def segment_hits(starts, ends):
    starts = np.asarray(starts, dtype=float).reshape(-1, 3)
    ends = np.asarray(ends, dtype=float).reshape(-1, 3)
    lengths = np.linalg.norm(ends - starts, axis=1)
    if np.any(lengths <= 0.03):
        raise ValueError("Ray segments are too short")
    directions = (ends - starts) / lengths[:, None]
    origins = starts + 0.01 * directions
    def point(values, vector_type):
        columns = [mi.Float(np.ascontiguousarray(values[:, k], dtype=np.float32))
                   for k in range(3)]
        return vector_type(*columns)
    rays = mi.Ray3f(point(origins, mi.Point3f), point(directions, mi.Vector3f))
    rays.maxt = mi.Float(np.ascontiguousarray(lengths - 0.02, dtype=np.float32))
    intersections = scene.mi_scene.ray_intersect_preliminary(rays)
    valid = np.asarray(intersections.is_valid(), dtype=bool).reshape(-1)
    distances = np.asarray(intersections.t, dtype=float).reshape(-1)
    primitive_ids = np.asarray(intersections.prim_index, dtype=np.uint32).reshape(-1)
    return valid, distances, primitive_ids, directions

positions = np.array([[p["x"], -p["y"], p["z"] + 1.5] for p in records])
clear_tx, clear_rx = list(tx_position), list(rx_position)
clear_hit, _, _, _ = segment_hits([clear_tx], [clear_rx])
if bool(clear_hit[0]):
    raise RuntimeError("此前直射对照位置出现几何遮挡，暂停测试")

# Search a bounded, deterministic selection of nearby road-point pairs.
anchor_indices = np.unique(np.r_[
    np.argmin(np.linalg.norm(positions - clear_tx, axis=1)),
    np.linspace(0, len(positions) - 1, 32, dtype=int)])
pairs, seen = [], set()
for anchor in anchor_indices:
    if records[int(anchor)]["is_junction"]:
        continue
    distances = np.linalg.norm(positions - positions[anchor], axis=1)
    candidates = np.flatnonzero((distances >= 20) & (distances <= 150))
    candidates = np.array([i for i in candidates if not records[int(i)]["is_junction"]], dtype=int)
    if candidates.size == 0:
        continue
    candidates = candidates[np.argsort(distances[candidates])]
    candidates = candidates[np.linspace(0, candidates.size - 1,
                                        min(128, candidates.size), dtype=int)]
    for candidate in candidates:
        key = tuple(sorted((int(anchor), int(candidate))))
        if key not in seen:
            seen.add(key)
            pairs.append((int(anchor), int(candidate)))
if not pairs:
    raise RuntimeError("没有找到待检查的道路采样点对")

indices = np.asarray(pairs, dtype=int)
starts, ends = positions[indices[:, 0]], positions[indices[:, 1]]
lengths = np.linalg.norm(ends - starts, axis=1)
print("正在检查 %d 对道路位置的真实几何遮挡……" % len(pairs), flush=True)
hit, hit_distance, primitive_ids, directions = segment_hits(
    np.concatenate([starts, ends]), np.concatenate([ends, starts]))
n = len(pairs)
blocked = (hit[:n] & hit[n:] & (hit_distance[:n] > 1.0)
           & (hit_distance[n:] > 1.0)
           & (hit_distance[:n] < lengths - 1.0)
           & (hit_distance[n:] < lengths - 1.0))
choices = np.flatnonzero(blocked)
if choices.size == 0:
    raise RuntimeError("本组采样没有找到两端留有余量的遮挡点对；未标记测试通过")
chosen = int(choices[np.argmin(lengths[choices])])
source_index, target_index = pairs[chosen]
blocked_tx, blocked_rx = starts[chosen].tolist(), ends[chosen].tolist()
intersection_position = (starts[chosen] +
                         (0.01 + hit_distance[chosen]) * directions[chosen]).tolist()
print("已找到几何遮挡点对，距离 %.3f 米" % lengths[chosen], flush=True)
print("遮挡点：", intersection_position, flush=True)
print("遮挡三角形编号：", int(primitive_ids[chosen]), flush=True)

scene.add(Transmitter(name="test_tx", position=clear_tx))
scene.add(Receiver(name="test_rx", position=clear_rx))
solver = PathSolver()
results = []
for label, tx, rx, expected_count in [
    ("LOS_CONTROL", clear_tx, clear_rx, 1),
    ("BLOCKED", blocked_tx, blocked_rx, 0),
]:
    scene.get("test_tx").position = tx
    scene.get("test_rx").position = rx
    print("开始仅直射测试：", label, flush=True)
    start = time.time()
    paths = solver(scene=scene, max_depth=0, los=True,
                   specular_reflection=False, diffuse_reflection=False,
                   refraction=False, max_num_paths_per_src=1000,
                   samples_per_src=1000, synthetic_array=True, seed=42)
    valid = np.asarray(paths.valid, dtype=bool).reshape(-1)
    delays = np.asarray(paths.tau, dtype=float).reshape(-1)
    if valid.size != delays.size:
        raise RuntimeError("路径有效标记和时延数组不一致")
    delays = delays[valid]
    actual_count = int(delays.size)
    print("%s：有效直射路径数=%d，耗时=%.3f 秒" % (
        label, actual_count, time.time() - start), flush=True)
    results.append({"case": label, "tx_position": tx, "rx_position": rx,
                    "expected_los_count": expected_count,
                    "actual_los_count": actual_count,
                    "delay_ns": (delays * 1e9).tolist()})

output = Path("/workspace/results/town06-blockage-result.json")
output.parent.mkdir(parents=True, exist_ok=True)
output.write_text(json.dumps({
    "scene": "/workspace/town06-sionna/rf-merged/scene.xml",
    "scope": "Static geometry, uniform concrete, direct paths only; reflections and refraction disabled",
    "searched_pair_count": len(pairs), "blocked_pair_count": int(choices.size),
    "blocked_source_carla_waypoint": records[source_index],
    "blocked_target_carla_waypoint": records[target_index],
    "intersection_position": intersection_position,
    "intersection_triangle_id": int(primitive_ids[chosen]),
    "cases": results,
}, indent=2) + "\n")
print("结果文件：", output, flush=True)
if any(item["actual_los_count"] != item["expected_los_count"] for item in results):
    raise RuntimeError("直射结果与几何遮挡对照不一致，尚未通过")
print("TOWN06_BLOCKAGE_OK", flush=True)
