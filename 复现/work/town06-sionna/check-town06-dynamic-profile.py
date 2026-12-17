"""Time live vehicle updates and ray requests without CARLA, OpenCDA, or ns-3.

Run against the Town06 dynamic Sionna service. Stops that service on completion.
"""
import json
from pathlib import Path
import socket
import statistics
import time


BASE = Path(__file__).resolve().parent
OUTPUT = Path("/workspace/results/town06-dynamic-profile-result.json")
roads = json.loads((BASE / "town06-carla-road-points.json").read_text())
point = next(p for p in roads if p["road_id"] == 3 and p["lane_id"] == 3
             and abs(p["s"] - 10.0) < 1e-5)

sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
sock.connect(("127.0.0.1", 8103))
sock.settimeout(180.0)


def request(message, expected):
    start = time.perf_counter()
    sock.send(message.encode("ascii"))
    reply = sock.recv(65535).decode("ascii")
    elapsed_ms = (time.perf_counter() - start) * 1000.0
    if not reply.startswith(expected):
        raise RuntimeError("Unexpected reply for %s: %s" % (message, reply))
    return reply[len(expected):], elapsed_ms


def update(actor, x):
    fields = [x, point["y"], point["z"], 0.0, 0.0, 0.0, 0.0]
    reply, elapsed = request(
        "LOC_UPDATE:%d,%s" % (actor, ",".join("%.12g" % v for v in fields)),
        "LOC_CONFIRM:")
    if reply != str(actor):
        raise RuntimeError("Unexpected actor acknowledgement: %s" % reply)
    return elapsed


results = {"update_only_ms": [], "update_before_ray_ms": [],
           "ray_request_ms": [], "ray_delay_s": []}
try:
    update(9902, point["x"] + 10.0)
    for step in range(8):
        elapsed = update(9901, point["x"] + 0.6 * step)
        results["update_only_ms"].append(elapsed)
        print("UPDATE_ONLY %d: %.1f ms" % (step, elapsed), flush=True)

    for step in range(3):
        elapsed = update(9901, point["x"] + 4.8 + 0.6 * step)
        results["update_before_ray_ms"].append(elapsed)
        delay, ray_ms = request("CALC_REQUEST_DELAY:9901,9902",
                                "CALC_DONE_DELAY:")
        results["ray_request_ms"].append(ray_ms)
        results["ray_delay_s"].append(float(delay))
        print("UPDATE_AND_RAY %d: update=%.1f ms, ray=%.1f ms" %
              (step, elapsed, ray_ms), flush=True)

    results["median_update_only_ms"] = statistics.median(results["update_only_ms"])
    results["median_update_before_ray_ms"] = statistics.median(results["update_before_ray_ms"])
    results["median_ray_request_ms"] = statistics.median(results["ray_request_ms"])
    OUTPUT.parent.mkdir(parents=True, exist_ok=True)
    OUTPUT.write_text(json.dumps(results, indent=2) + "\n")
    print("RESULT_FILE=%s" % OUTPUT, flush=True)
    print("TOWN06_DYNAMIC_PROFILE_OK", flush=True)
finally:
    sock.send(b"SHUTDOWN_SIONNA")
    sock.close()
