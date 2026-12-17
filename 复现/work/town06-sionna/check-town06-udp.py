"""Sequential UDP checks against the separately started Town06 service.

On success, send SHUTDOWN_SIONNA to remove diagnostic actors before a real run.
No CARLA server or ns-3 process is needed for this interface check.
"""
import ast
import fcntl
import json
import math
from pathlib import Path
import socket
import time


folder = Path(__file__).resolve().parent
waypoints = json.loads((folder / "town06-carla-road-points.json").read_text())
blocked_reference = json.loads(
    (folder.parent / "results/town06-blockage-result.json").read_text())
ids = ("9001", "veh9002")
address = ("127.0.0.1", 8103)


def waypoint(s):
    matches = [point for point in waypoints
               if point["road_id"] == 3 and point["lane_id"] == 3
               and abs(point["s"] - s) < 1e-5]
    if len(matches) != 1:
        raise ValueError(f"Missing unique road=3, lane=3, s={s} waypoint")
    return matches[0]


def main():
    lock = open("/tmp/town06-udp-check.lock", "a")
    try:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except BlockingIOError:
        raise SystemExit("UDP 检查已在运行，请勿重复启动")
    sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    sock.connect(address)
    sock.settimeout(30.0)

    def request(message, prefix):
        print("发送：", message, flush=True)
        start = time.time()
        sock.send(message.encode("ascii"))
        response = sock.recv(65535).decode("ascii")
        print("收到：", response, flush=True)
        if not response.startswith(prefix):
            raise RuntimeError(f"Unexpected UDP response: {response}")
        return response[len(prefix):], time.time() - start

    cases = [
        ("LOS_10M", waypoint(20), waypoint(10), True),
        ("RX_MOVED", waypoint(20), waypoint(0), True),
        ("BLOCKED", blocked_reference["blocked_source_carla_waypoint"],
         blocked_reference["blocked_target_carla_waypoint"], False),
    ]
    results = []
    try:
        for label, tx, rx, expect_los in cases:
            print("\n检查阶段：", label, flush=True)
            for actor_id, point in zip(ids, (tx, rx)):
                values = [point["x"], point["y"], point["z"],
                          point["yaw_degrees"], 0, 0, 0]
                message = "LOC_UPDATE:" + actor_id + "," + ",".join(
                    format(value, ".12g") for value in values)
                confirmation, _ = request(message, "LOC_CONFIRM:")
                if confirmation != actor_id:
                    raise RuntimeError("Position confirmation changed the original actor ID")
            pair = ",".join(ids)
            delay_text, delay_wall_time = request("CALC_REQUEST_DELAY:" + pair,
                                                 "CALC_DONE_DELAY:")
            loss_text, _ = request("CALC_REQUEST_PATHGAIN:" + pair,
                                   "CALC_DONE_PATHGAIN:")
            los_text, _ = request("CALC_REQUEST_LOS:" + pair, "CALC_DONE_LOS:")
            delay, loss = float(delay_text), float(loss_text)
            los_value = ast.literal_eval(los_text)
            if not isinstance(los_value, list) or len(los_value) != 1:
                raise RuntimeError(f"Unexpected original-server LOS format: {los_text}")
            actual_los = los_value[0]
            if type(actual_los) is not bool:
                raise RuntimeError("LOS result is not boolean")
            distance = math.sqrt(sum((tx[key] - rx[key])**2 for key in ("x", "y", "z")))
            entry = {"case": label, "tx_carla": tx, "rx_carla": rx,
                     "distance_m": distance, "delay_s": delay,
                     "path_loss_db": loss, "los": actual_los,
                     "expected_los": expect_los,
                     "delay_request_wall_seconds": delay_wall_time}
            results.append(entry)
            print("%s：距离 %.3f m，时延 %.3f ns，路径损耗 %.3f dB，LOS=%s" % (
                label, distance, delay * 1e9, loss, actual_los), flush=True)
            if not math.isfinite(delay) or delay < 0 or not math.isfinite(loss):
                raise RuntimeError("Non-finite or invalid channel response")
            if actual_los != expect_los:
                raise RuntimeError(f"{label}: LOS state differs from the verified static scene")
            if expect_los:
                if abs(delay - distance / 299792458) > 1e-10:
                    raise RuntimeError(f"{label}: delay does not match the current antenna positions")
                if loss >= 300:
                    raise RuntimeError(f"{label}: unexpectedly returned no-path loss sentinel")
        if abs(results[1]["delay_s"] - results[0]["delay_s"]) < 1e-9:
            raise RuntimeError("Moving the receiver did not change delay as expected")
        output = folder.parent / "results/town06-udp-check.json"
        output.write_text(json.dumps({
            "scope": "UDP adapter, static Town06 geometry, moving antennas; no dynamic vehicle bodies",
            "original_server_no_path_policy": "300 dB loss and 100000 s delay if no valid paths",
            "cases": results,
        }, indent=2) + "\n")
        print("结果文件：", output, flush=True)
        print("TOWN06_UDP_CHECK_OK", flush=True)
        sock.send(b"SHUTDOWN_SIONNA")
        print("已发送 SHUTDOWN_SIONNA，停止诊断服务并清理测试车辆。", flush=True)
    except Exception:
        output = folder.parent / "results/town06-udp-check-partial.json"
        output.write_text(json.dumps({"cases": results}, indent=2) + "\n")
        print("未通过；保留服务供检查。部分结果：", output, flush=True)
        raise
    finally:
        sock.close()


if __name__ == "__main__":
    main()
