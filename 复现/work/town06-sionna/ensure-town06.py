"""Explicitly select and verify Town06 before starting OpenCDA."""
import json
from pathlib import Path

import carla


client = carla.Client("127.0.0.1", 2000)
client.set_timeout(120.0)
print("正在检查 CARLA 地图……", flush=True)
world = client.get_world()
current = world.get_map().name
print("当前地图：", current, flush=True)
if current.rsplit("/", 1)[-1] != "Town06":
    vehicles = world.get_actors().filter("vehicle.*")
    if len(vehicles):
        raise RuntimeError("当前世界已有车辆，未自动重载地图；请先检查现有仿真")
    print("正在切换到 Town06，请保留 CARLA 窗口并等待……", flush=True)
    world = client.load_world("Town06")
else:
    print("已经是 Town06，复用当前世界，不重复加载。", flush=True)

confirmed = world.get_map().name
if confirmed.rsplit("/", 1)[-1] != "Town06":
    raise RuntimeError(f"地图未切换成功：{confirmed}")
settings = world.get_settings()
print("CARLA_SERVER:", client.get_server_version(), flush=True)
print("CARLA_MAP:", confirmed, flush=True)
print("SYNCHRONOUS_MODE:", settings.synchronous_mode, flush=True)
output = Path("/workspace/results/town06-carla-ready.json")
output.parent.mkdir(parents=True, exist_ok=True)
output.write_text(json.dumps({"server_version": client.get_server_version(),
                              "map": confirmed,
                              "synchronous_mode": settings.synchronous_mode}, indent=2) + "\n")
print("TOWN06_OK", flush=True)
