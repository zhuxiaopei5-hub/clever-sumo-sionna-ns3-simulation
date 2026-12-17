"""Check that a taller moving Sionna proxy blocks and restores a Town06 LOS link."""
import ast
import json
import math
from pathlib import Path
import socket

BASE = Path(__file__).resolve().parent
OUTPUT = Path("/workspace/results/town06-dynamic-blocker-result.json")
roads = json.loads((BASE / "town06-carla-road-points.json").read_text())


def road_point(s):
    found = [p for p in roads if p["road_id"] == 3 and p["lane_id"] == 3
             and abs(p["s"] - s) < 1e-5]
    if len(found) != 1:
        raise RuntimeError("Missing unique waypoint s=%s" % s)
    return found[0]


tx, rx = road_point(10.0), road_point(20.0)
dx, dy = rx["x"] - tx["x"], -(rx["y"] - tx["y"])
yaw_deg = -math.degrees(math.atan2(dy, dx))
distance = math.hypot(dx, dy)
middle = {key: (tx[key] + rx[key]) / 2 for key in ("x", "y", "z")}
aside = dict(middle)
aside["x"] -= 8.0 * dy / distance
aside["y"] -= 8.0 * dx / distance

sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
sock.connect(("127.0.0.1", 8103))
sock.settimeout(180.0)


def request(message, prefix):
    sock.send(message.encode("ascii"))
    response = sock.recv(65535).decode("ascii")
    if not response.startswith(prefix):
        raise RuntimeError("Unexpected reply: %s" % response)
    return response[len(prefix):]


def update(actor, point):
    fields = [point["x"], point["y"], point["z"], yaw_deg, 0, 0, 0]
    reply = request("LOC_UPDATE:%d,%s" %
                    (actor, ",".join("%.12g" % v for v in fields)),
                    "LOC_CONFIRM:")
    if reply != str(actor):
        raise RuntimeError("Wrong location confirmation: %s" % reply)


def los(label):
    raw = request("CALC_REQUEST_LOS:9001,9002", "CALC_DONE_LOS:")
    value = ast.literal_eval(raw)
    if not isinstance(value, list) or len(value) != 1 or type(value[0]) is not bool:
        raise RuntimeError("Unexpected LOS response: %r" % value)
    print("%s: LOS=%s" % (label, value[0]), flush=True)
    return value[0]


try:
    update(9001, tx)
    update(9002, rx)
    baseline = los("endpoint_cars_only")
    update(9003, middle)  # XML slot 3 is the 2.4 m diagnostic proxy.
    blocked = los("tall_vehicle_in_link")
    update(9003, aside)
    restored = los("tall_vehicle_moved_aside")
    result = {"scope": "diagnostic tall proxy only; not a calibrated vehicle model",
              "baseline_los": baseline, "blocked_los": blocked,
              "restored_los": restored, "yaw_degrees": yaw_deg}
    OUTPUT.parent.mkdir(parents=True, exist_ok=True)
    OUTPUT.write_text(json.dumps(result, indent=2) + "\n")
    print("RESULT_FILE=%s" % OUTPUT, flush=True)
    if not baseline or blocked or not restored:
        raise RuntimeError("Expected LOS sequence True/False/True")
    print("TOWN06_DYNAMIC_BLOCKER_OK", flush=True)
finally:
    try:
        sock.send(b"SHUTDOWN_SIONNA")
    finally:
        sock.close()
