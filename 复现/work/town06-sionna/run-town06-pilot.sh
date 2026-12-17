#!/usr/bin/env bash
# Run inside van3twin-carla after CARLA and OpenCDA are ready.
set -euo pipefail

sim_time="${1:-2}"
case "$sim_time" in
  2|10|20) ;;
  *) echo "诊断脚本支持 2、10 或 20 秒仿真时间。" >&2; exit 1 ;;
esac
metric_mode="${2:-off}"
case "$metric_mode" in
  off|on) ;;
  *) echo "第二个参数仅支持 off 或 on（是否统计 PRR/时延）。" >&2; exit 1 ;;
esac
sionna_mode="${3:-on}"
case "$sionna_mode" in
  off|on) ;;
  *) echo "第三个参数仅支持 off 或 on（是否启用 Sionna 信道）。" >&2; exit 1 ;;
esac
scene_mode="${4:-static}"
case "$scene_mode" in
  static|dynamic) ;;
  *) echo "第四个参数仅支持 static 或 dynamic（Sionna 场景）。" >&2; exit 1 ;;
esac
if [[ "$sionna_mode" == off && "$scene_mode" == dynamic ]]; then
  echo "动态车辆场景需要启用 Sionna。" >&2
  exit 1
fi
if [[ "$sionna_mode" == on ]]; then
  if [[ "$scene_mode" == dynamic ]] &&
     ! pgrep -f '[/]workspace/town06-sionna/run-town06-sionna-dynamic.py' >/dev/null; then
    echo "动态 Sionna 服务未运行；请先启动 run-town06-sionna-dynamic.py。" >&2
    exit 1
  fi
  if [[ "$scene_mode" == static ]] &&
     pgrep -f '[/]workspace/town06-sionna/run-town06-sionna-dynamic.py' >/dev/null; then
    echo "当前运行的是动态 Sionna 服务，不能将结果标记为静态场景。" >&2
    exit 1
  fi
fi

root=/home/sim/VaN3Twin/ns-3-dev
executable="$root/build/src/automotive/examples/ns3-dev-v2v-carla-80211p-optimized"
if [[ ! -x "$executable" ]]; then
  echo "未找到已编译的示例；请在 van3twin-carla 容器中运行。" >&2
  exit 1
fi
exec 9>/tmp/town06-ns3-run.lock
flock -n 9 || { echo "Town06 ns-3 启动任务已在运行，请勿重复启动。" >&2; exit 1; }
if pgrep -f '(^|/)(ns3-dev-v2v-carla-80211p-optimized|ns3-dev-v2v-carla-nrv2x-optimized)( |$)' >/dev/null; then
  echo "已有 CARLA ns-3 示例进程，未启动第二份。" >&2
  exit 1
fi

cd "$root"
stamp="$(TZ=Asia/Shanghai date +%Y%m%d-%H%M%S)"
metric_suffix=""
metric_flag=false
if [[ "$metric_mode" == on ]]; then
  metric_suffix="-metrics"
  metric_flag=true
fi
sionna_suffix=""
if [[ "$sionna_mode" == off ]]; then
  sionna_suffix="-nosionna"
fi
scene_suffix=""
if [[ "$scene_mode" == dynamic ]]; then
  scene_suffix="-dynamic"
fi
run_dir="/workspace/results/town06-4way-pilot-${sim_time}s${metric_suffix}${sionna_suffix}${scene_suffix}-${stamp}"
mkdir "$run_dir"
cp -- CARLA-OpenCDA.conf "$run_dir/"
cp -- /home/sim/OpenCDA/opencda/scenario_testing/config_yaml/ms_van3t_example.yaml "$run_dir/"
cp -- /home/sim/OpenCDA/opencda/scenario_testing/config_yaml/default.yaml "$run_dir/"
if [[ "$scene_mode" == dynamic ]]; then
  cp -- /workspace/town06-sionna/rf-dynamic-slots/manifest.json "$run_dir/"
else
  cp -- /workspace/town06-sionna/rf-merged/merge-summary.json "$run_dir/"
fi
channel_csv="$root/src/sionna/sionna_log.csv"
csv_start=0
if [[ -f "$channel_csv" ]]; then
  csv_start="$(stat -c %s "$channel_csv")"
fi

args=(
  --opencda-config=ms_van3t_example
  --carla-host=localhost --carla-port=2000
  --opencda-host=localhost --opencdaCI-port=1337
  --carla-manual=true --opencda-manual=true
  "--sim-time=$sim_time" --tx-power=23 --datarate=12
  --penetrationRate=1 "--met-sup=$metric_flag"
  "--csv-log=$run_dir/cam"
)
if [[ "$sionna_mode" == on ]]; then
  args+=(--sionna=true --sionna-local-machine=true
    --sionna-server-ip=127.0.0.1 --sionna-verbose=true)
fi
if [[ "$metric_mode" == on ]]; then
  args+=("--csv-log-cumulative=$run_dir/summary")
fi
printf '%q ' "$executable" "${args[@]}" > "$run_dir/command.txt"
printf '\n' >> "$run_dir/command.txt"
echo "RUN_DIR=$run_dir"
observer_pid=""
stop_observer() {
  if [[ -n "$observer_pid" ]]; then
    if kill -0 "$observer_pid" 2>/dev/null; then
      kill -TERM "$observer_pid" 2>/dev/null || true
    fi
    wait "$observer_pid" 2>/dev/null || true
    observer_pid=""
  fi
}
trap stop_observer EXIT
/home/sim/miniforge3/envs/msvan3t_carla/bin/python -u \
  /workspace/town06-sionna/observe-vehicles.py \
  --output "$run_dir/vehicle-state.csv" --ready "$run_dir/observer.ready" \
  > "$run_dir/observer.log" 2>&1 &
observer_pid=$!
for attempt in {1..100}; do
  [[ -s "$run_dir/observer.ready" ]] && break
  if ! kill -0 "$observer_pid" 2>/dev/null; then
    cat "$run_dir/observer.log" >&2
    echo "车辆监视器未启动，未运行 ns-3。" >&2
    exit 1
  fi
  sleep 0.1
done
if [[ ! -s "$run_dir/observer.ready" ]]; then
  echo "车辆监视器未就绪，未运行 ns-3；请查看 $run_dir/observer.log" >&2
  exit 1
fi
echo "开始 ${sim_time} 秒仿真时间的四方联动通路检查；实际运行时间可能更长。"
set +e
"$executable" "${args[@]}" 2>&1 | tee "$run_dir/ns3.log"
ns3_exit=${PIPESTATUS[0]}
set -e
stop_observer

# Preserve logs and only this run's newly appended channel CSV records.
python3 - "$run_dir" "$channel_csv" "$csv_start" "$ns3_exit" "$sim_time" "$metric_mode" "$sionna_mode" "$scene_mode" <<'PY'
from pathlib import Path
import csv
import json
import math
import shutil
import sys

run_dir, source = Path(sys.argv[1]), Path(sys.argv[2])
start, exit_code = int(sys.argv[3]), int(sys.argv[4])
new_bytes = 0
if sys.argv[7] == "on" and source.is_file():
    with source.open("rb") as reader:
        header = reader.readline()
        reader.seek(start)
        added = reader.read()
    new_bytes = len(added)
    if added:
        (run_dir / "sionna-channel.csv").write_bytes((header if start else b"") + added)
scene_mode = sys.argv[8]
log_names = ["opencda-town06-linked.log"]
if sys.argv[7] == "on":
    log_names.append("town06-sionna-dynamic.log" if scene_mode == "dynamic"
                     else "town06-sionna-linked.log")
for name in log_names:
    path = run_dir.parent / name
    if path.is_file():
        shutil.copyfile(path, run_dir / name)
carla_logs = list(run_dir.parent.glob("carla-town06-linked-*.log"))
if carla_logs:
    path = max(carla_logs, key=lambda item: item.stat().st_mtime)
    shutil.copyfile(path, run_dir / "carla.log")
(run_dir / "run-summary.json").write_text(json.dumps({
    "purpose": ("controlled diagnostic comparison with the Sionna-on run"
                if sys.argv[7] == "off" else "functional connectivity pilot"),
    "sim_time_s": float(sys.argv[5]), "radio": "80211p", "tx_power_dbm": 23,
    "datarate_mbps": 12, "penetration_rate": 1,
    "metric_supervisor": sys.argv[6] == "on",
    "sionna_enabled": sys.argv[7] == "on",
    "scene_mode": scene_mode,
    "scene": ("/workspace/town06-sionna/rf-dynamic-slots/scene.xml"
              if scene_mode == "dynamic" else "/workspace/town06-sionna/rf-merged/scene.xml"),
    "antenna_height_above_vehicle_ground_m": (None if sys.argv[7] == "off" else
                                               2.0 if scene_mode == "dynamic" else 1.5),
    "channel_scope": ("static Town06 with moving low-poly vehicle proxies; 2.0 m antennas; uncalibrated car material; no Doppler"
                      if scene_mode == "dynamic" else
                      "static Town06, uniform concrete, moving antennas; no dynamic vehicle bodies or Doppler"
                      if sys.argv[7] == "on" else "Sionna disabled; uses the ns-3 propagation configuration"),
    "ns3_exit": exit_code, "sionna_csv_new_bytes": new_bytes,
    "service_logs": "snapshots at the end of ns-3; services may remain active",
}, indent=2) + "\n")
groups = {}
with (run_dir / "vehicle-state.csv").open() as stream:
    for row in csv.DictReader(stream):
        groups.setdefault(row["actor_id"], []).append(row)
summary = {}
for actor, rows in groups.items():
    x0, y0 = float(rows[0]["x"]), float(rows[0]["y"])
    displacement = max(math.hypot(float(row["x"]) - x0, float(row["y"]) - y0) for row in rows)
    max_speed = max(float(row["speed_mps"]) for row in rows)
    summary[actor] = {
        "samples": len(rows), "max_horizontal_displacement_m": displacement,
        "max_speed_mps": max_speed,
        "max_throttle": max(float(row["throttle"]) for row in rows),
        "max_brake": max(float(row["brake"]) for row in rows),
        "brake_above_half_samples": sum(float(row["brake"]) > .5 for row in rows),
        "hand_brake_samples": sum(row["hand_brake"] == "True" for row in rows),
        "at_red_light_samples": sum(row["at_traffic_light"] == "True" and row["traffic_light_state"] == "Red" for row in rows),
    }
    print("VEHICLE %s: max_horizontal_displacement=%.3f m, max_speed=%.3f m/s" % (
        actor, displacement, max_speed))
(run_dir / "vehicle-motion-summary.json").write_text(json.dumps(summary, indent=2) + "\n")
moving_count = sum(item["max_horizontal_displacement_m"] >= 1.0
                   for item in summary.values())
summary_path = run_dir / "run-summary.json"
run_summary = json.loads(summary_path.read_text())
run_summary["observed_vehicle_count"] = len(summary)
run_summary["moving_vehicle_count_ge_1m"] = moving_count
run_summary["mobility_observed"] = moving_count > 0
summary_path.write_text(json.dumps(run_summary, indent=2) + "\n")
print("MOTION_CHECK: %d/%d vehicles moved at least 1 m" %
      (moving_count, len(summary)))
PY

printf 'NS3_EXIT=%s\nRUN_DIR=%s\n' "$ns3_exit" "$run_dir"
exit "$ns3_exit"
