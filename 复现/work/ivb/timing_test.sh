#!/usr/bin/env bash
# Inside van3twin-ivb: measure ray-tracing cost for each maximum interaction count.
# Usage: timing_test.sh <sim-time> <limit-seconds> <depth>...
set -u
sim=$1; limit=$2; shift 2
export DRJIT_LIBLLVM_PATH=/lib/x86_64-linux-gnu/libLLVM-14.so.1 CUDA_VISIBLE_DEVICES=-1 TF_CPP_MIN_LOG_LEVEL=3
for depth in "$@"; do
  out=/workspace/ivb/runs/timing-d$depth; mkdir -p "$out"
  /home/sim/venvs/sionna101/bin/python -u /workspace/ivb/sionna_server.py "$depth" > "$out/server.log" 2>&1 &
  srv=$!
  for _ in $(seq 120); do grep -q "Setup complete" "$out/server.log" && break; kill -0 $srv 2>/dev/null || break; sleep 1; done
  if ! grep -q "Setup complete" "$out/server.log"; then
    echo "depth=$depth server failed"; kill $srv 2>/dev/null; continue
  fi
  ( while kill -0 $srv 2>/dev/null; do ps -o rss= -p $srv; sleep 5; done ) > "$out/rss.txt" &
  timeout "$limit" bash /workspace/ivb/run_case.sh "timing-d$depth" "$sim" 1 --interference=true \
    --sionna=true --sionna-local-machine=true --sionna-server-ip=127.0.0.1 &
  run=$!
  # ns-3 blocks forever on a dead server, so stop the run as soon as the server exits.
  while kill -0 $run 2>/dev/null; do
    if ! kill -0 $srv 2>/dev/null; then
      echo "depth=$depth SERVER DIED"; pkill -x timeout; pkill -f ns3-dev-v2v-coexistence; break
    fi
    sleep 2
  done
  wait $run
  echo "depth=$depth run-exit=$?"
  kill $srv 2>/dev/null; wait $srv 2>/dev/null
done
echo timing-finished
