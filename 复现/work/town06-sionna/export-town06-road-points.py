"""Read CARLA road coordinates from OpenDRIVE without starting a server."""
import json
from pathlib import Path

import carla


folder = Path(__file__).resolve().parent
source = folder / "Town06-source.xodr"
print("正在离线读取 Town06 道路，不连接 CARLA 服务器……", flush=True)
road_map = carla.Map("Town06", source.read_text(encoding="utf-8"))
waypoints = sorted(
    road_map.generate_waypoints(10.0),
    key=lambda point: (point.road_id, point.lane_id, point.s),
)
if not waypoints:
    raise RuntimeError("No road waypoints were generated")
records = []
for waypoint in waypoints:
    transform = waypoint.transform
    location = transform.location
    records.append({
        "road_id": waypoint.road_id,
        "lane_id": waypoint.lane_id,
        "s": waypoint.s,
        "is_junction": waypoint.is_junction,
        "lane_width": waypoint.lane_width,
        "x": location.x, "y": location.y, "z": location.z,
        "yaw_degrees": transform.rotation.yaw,
    })
target = folder / "town06-carla-road-points.json"
target.write_text(json.dumps(records, indent=2) + "\n", encoding="utf-8")
print("道路采样点数：", len(records), flush=True)
for record in records[:5]:
    print("road=%s lane=%s xyz=(%.3f, %.3f, %.3f)" % (
        record["road_id"], record["lane_id"],
        record["x"], record["y"], record["z"],
    ), flush=True)
print("输出文件：", target, flush=True)
print("TOWN06_ROAD_POINTS_OK", flush=True)
