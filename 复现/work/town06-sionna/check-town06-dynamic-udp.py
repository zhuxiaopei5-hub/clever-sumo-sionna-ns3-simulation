"""Probe the experimental dynamic-car Sionna service without CARLA or ns-3.

On success the probe sends SHUTDOWN_SIONNA so a live run can start cleanly.
"""
import ast
import fcntl
import json
import math
from pathlib import Path
import socket
import time

BASE = Path(__file__).resolve().parent
OUTPUT = Path("/workspace/results/town06-dynamic-udp-result.json")
LOCK = open("/tmp/town06-dynamic-udp.lock", "a")
try:
    fcntl.flock(LOCK, fcntl.LOCK_EX | fcntl.LOCK_NB)
except BlockingIOError:
    raise SystemExit("Town06 dynamic UDP probe is already running")

roads = json.loads((BASE / "town06-carla-road-points.json").read_text())


def road_point(s):
    found = [p for p in roads if p["road_id"] == 3 and p["lane_id"] == 3
             and abs(p["s"] - s) < 1e-5]
    if len(found) != 1:
        raise RuntimeError("Missing unique waypoint s=%s" % s)
    return found[0]


tx_point, rx_point = road_point(10.0), road_point(20.0)
model_dx = rx_point["x"] - tx_point["x"]
model_dy = -(rx_point["y"] - tx_point["y"])
carla_yaw = -math.degrees(math.atan2(model_dy, model_dx))
length = math.hypot(model_dx, model_dy)
side_x = 8.0 * (-model_dy / length)
side_y = -8.0 * (model_dx / length)
middle = {key: (tx_point[key] + rx_point[key]) / 2 for key in ("x", "y", "z")}
aside = dict(middle, x=middle["x"] + side_x, y=middle["y"] + side_y)

sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
sock.connect(("127.0.0.1", 8103))
sock.settimeout(180.0)


def request(message, prefix):
    sock.send(message.encode("ascii"))
    response = sock.recv(65535).decode("ascii")
    if not response.startswith(prefix):
        raise RuntimeError("Unexpected UDP reply: %s" % response)
    return response[len(prefix):]


def update(actor, p):
    values = [p["x"], p["y"], p["z"], carla_yaw, 0.0, 0.0, 0.0]
    message = "LOC_UPDATE:%d,%s" % (actor, ",".join("%.12g" % x for x in values))
    reply = request(message, "LOC_CONFIRM:")
    if reply != str(actor):
        raise RuntimeError("Unexpected location acknowledgement: %s" % reply)


def channel(label):
    pair = "9001,9002"
    loss = float(request("CALC_REQUEST_PATHGAIN:" + pair, "CALC_DONE_PATHGAIN:"))
    delay = float(request("CALC_REQUEST_DELAY:" + pair, "CALC_DONE_DELAY:"))
    raw_los = ast.literal_eval(request("CALC_REQUEST_LOS:" + pair,
                                       "CALC_DONE_LOS:"))
    if not isinstance(raw_los, list) or len(raw_los) != 1 or type(raw_los[0]) is not bool:
        raise RuntimeError("Unexpected LOS reply: %r" % raw_los)
    row = {"case": label, "path_loss_db": loss, "delay_s": delay,
           "los": raw_los[0]}
    print("%s: LOS=%s, path_loss=%.3f dB, delay=%.3f ns" %
          (label, row["los"], loss, delay * 1e9), flush=True)
    if not math.isfinite(loss) or not math.isfinite(delay):
        raise RuntimeError("Non-finite channel result")
    return row


results = []
try:
    update(9001, tx_point)
    update(9002, rx_point)
    results.append(channel("endpoint_cars_only"))
    update(9003, middle)
    results.append(channel("midpoint_car_added"))
    update(9003, aside)
    results.append(channel("midpoint_car_aside"))
    if not all(row["los"] for row in results):
        raise RuntimeError("Own-body occlusion returned despite 2.0 m antenna clearance")
    OUTPUT.parent.mkdir(parents=True, exist_ok=True)
    OUTPUT.write_text(json.dumps({
        "scope": "experimental dynamic low-poly cars; 2.0 m roof-clear antennas",
        "scene": str(BASE / "rf-dynamic-slots/scene.xml"),
        "actors": [9001, 9002, 9003], "cases": results,
        "path_loss_difference_is_not_required": True,
    }, indent=2) + "\n")
    print("结果文件：", OUTPUT, flush=True)
    print("TOWN06_DYNAMIC_UDP_OK", flush=True)
    sock.send(b"SHUTDOWN_SIONNA")
    print("诊断服务已收到停止请求。", flush=True)
finally:
    sock.close()
