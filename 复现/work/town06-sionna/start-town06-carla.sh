#!/usr/bin/env bash
# Run this script on the graphical Linux host, not inside a container.
set -euo pipefail

container=van3twin-carla
script_dir="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)"
shared_root="$(dirname -- "$script_dir")"
auth_file="$shared_root/van3twin-carla.xauth"

for program in podman xauth flock; do
  command -v "$program" >/dev/null || { echo "缺少宿主机命令：$program" >&2; exit 1; }
done
if [[ -z "${DISPLAY:-}" ]]; then
  echo "宿主机终端未设置 DISPLAY；请从图形桌面打开终端运行。" >&2
  exit 1
fi

exec 9>"/tmp/van3twin-town06-carla-start-${UID}.lock"
flock -n 9 || { echo "同一个 CARLA 启动脚本已经运行，请勿重复启动。" >&2; exit 1; }

if [[ "$(podman inspect --format '{{.State.Running}}' "$container")" != true ]]; then
  podman start "$container"
fi
if podman exec --user sim "$container" pgrep -f \
  '^/workspace/CARLA_0[.]9[.]12/CarlaUE4/Binaries/Linux/CarlaUE4-Linux-Shipping( |$)' >/dev/null; then
  echo "已有 CARLA 进程，未启动第二份。请先检查现有窗口。" >&2
  exit 1
fi

auth_tmp="$(mktemp)"
trap 'rm -f -- "$auth_tmp"' EXIT
xauth nlist "$DISPLAY" | sed 's/^..../ffff/' | xauth -f "$auth_tmp" nmerge -
if [[ ! -s "$auth_tmp" ]]; then
  echo "未取得当前图形会话的 X11 授权，未启动 CARLA。" >&2
  exit 1
fi
# Preserve the inode: this file is already bind-mounted into the running container.
cat -- "$auth_tmp" > "$auth_file"
chmod 600 "$auth_file"
echo "XAUTH_READY"

mkdir -p "$shared_root/results"
stamp="$(TZ=Asia/Shanghai date +%Y%m%d-%H%M%S)"
log_file="$shared_root/results/carla-town06-linked-${stamp}.log"
echo "LOG_FILE=$log_file"
echo "正在启动 CARLA；窗口出现后，请运行 ensure-town06.py 核对并选择地图。"
set +e
podman exec --user sim \
  -e DISPLAY="$DISPLAY" \
  -e XAUTHORITY=/tmp/van3twin.xauth \
  -e XDG_RUNTIME_DIR=/tmp/runtime-sim \
  -e SDL_VIDEODRIVER=x11 \
  "$container" bash -lc '
    mkdir -p "$XDG_RUNTIME_DIR"
    chmod 700 "$XDG_RUNTIME_DIR"
    cd /workspace/CARLA_0.9.12
    exec ./CarlaUE4.sh /Game/Carla/Maps/Town06 \
      -quality-level=Low \
      -windowed -ResX=800 -ResY=600 \
      -nosound
  ' 2>&1 | tee "$log_file"
carla_exit=${PIPESTATUS[0]}
set -e
printf 'CARLA_EXIT=%s\n' "$carla_exit"
exit "$carla_exit"
