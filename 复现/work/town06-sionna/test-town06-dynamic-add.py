"""Test adding and moving a car proxy at runtime in Sionna 1.0.1."""
import fcntl
import json
import time
from pathlib import Path

import numpy as np
import mitsuba as mi

mi.set_variant("llvm_ad_mono_polarized")

import drjit as dr
from sionna.rt import (load_scene, PlanarArray, Transmitter, Receiver,
                       PathSolver, SceneObject, ITURadioMaterial)


LOCK = open("/tmp/town06-dynamic-add.lock", "a")
try:
    fcntl.flock(LOCK, fcntl.LOCK_EX | fcntl.LOCK_NB)
except BlockingIOError:
    raise SystemExit("动态车辆对象 API 测试已在运行；请勿重复启动")

for name in ("SymbolicLoops", "SymbolicConditionals", "SymbolicCalls"):
    dr.set_flag(getattr(dr.JitFlag, name), False)

base = Path("/workspace/town06-sionna")
scene_file = base / "rf-merged/scene.xml"
manifest = json.loads((base / "rf-car-blocker-test/manifest.json").read_text())
mesh_file = base / "rf-car-blocker-test/meshes/car_blocker.ply"
output = Path("/workspace/results/town06-dynamic-add-result.json")

print("加载静态 Town06 场景……", flush=True)
start = time.time()
scene = load_scene(filename=str(scene_file), merge_shapes=False)
print("场景加载完成：%.2f 秒；初始对象数：%d" %
      (time.time() - start, len(scene.objects)), flush=True)

material = ITURadioMaterial(name="town06_car_proxy_material",
                            itu_type="metal", thickness=0.01,
                            scattering_coefficient=0.0,
                            xpd_coefficient=0.0)
scene.add(material)
car = SceneObject(fname=str(mesh_file), name="town06_dynamic_car_test",
                  radio_material=material)
scene.add(car)
print("运行时新增对象：", car.name, flush=True)
print("新增后场景对象数：", len(scene.objects), flush=True)

scene.frequency = 5.89e9
scene.bandwidth = 10e6
scene.tx_array = PlanarArray(num_rows=1, num_cols=1, vertical_spacing=0.5,
                             horizontal_spacing=0.5, pattern="iso", polarization="V")
scene.rx_array = PlanarArray(num_rows=1, num_cols=1, vertical_spacing=0.5,
                             horizontal_spacing=0.5, pattern="iso", polarization="V")
scene.add(Transmitter(name="dynamic_add_tx", position=manifest["tx_m"]))
scene.add(Receiver(name="dynamic_add_rx", position=manifest["rx_m"]))
solver = PathSolver()

def solve_los():
    paths = solver(scene=scene, max_depth=0, los=True,
                   specular_reflection=False, diffuse_reflection=False,
                   refraction=False, max_num_paths_per_src=1000,
                   samples_per_src=1000, synthetic_array=True, seed=42)
    return int(np.asarray(paths.valid, dtype=bool).sum())

blocked = solve_los()
print("运行时添加车辆后：有效直射路径数=%d" % blocked, flush=True)
center = manifest["vehicle_center_m"]
tx, rx = np.asarray(manifest["tx_m"]), np.asarray(manifest["rx_m"])
direction = rx[:2] - tx[:2]
direction = direction / np.linalg.norm(direction)
offset = 8.0 * np.array([-direction[1], direction[0]])
# The proxy mesh spans z=0..1.8 m. Sionna positions SceneObjects at their
# axis-aligned bounding-box center, so preserve the 0.9 m center height.
car.position = [center[0] + float(offset[0]),
                center[1] + float(offset[1]), center[2] + 0.9]
moved = solve_los()
print("移动运行时对象后：有效直射路径数=%d" % moved, flush=True)

result = {
    "scene": str(scene_file),
    "test_scope": "SceneObject added at runtime, then moved in static Town06",
    "vehicle_mesh_is_calibrated": False,
    "los_count_after_add": blocked,
    "los_count_after_move": moved,
    "vehicle_translation_m": [float(offset[0]), float(offset[1]), 0.0],
    "dynamic_scene_edit_api": "Scene.add(SceneObject); SceneObject.position setter",
}
output.parent.mkdir(parents=True, exist_ok=True)
output.write_text(json.dumps(result, indent=2) + "\n")
print("结果文件：", output, flush=True)
if blocked != 0 or moved <= 0:
    raise RuntimeError("运行时 SceneObject 添加/移动未通过链路遮挡对照")
print("TOWN06_DYNAMIC_ADD_OK", flush=True)
