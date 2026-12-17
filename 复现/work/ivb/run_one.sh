#!/usr/bin/env bash
# Inside a van3twin-ivb container: run one Section IV-B case.
# Usage: run_one.sh <case> <group> <sim-time> <seed> <max-depth> [limit-seconds]
#   A  vanilla ms-van3t: no coexistence module, stochastic 3GPP LOS
#   A2 ms-van3t + coexistence, stochastic 3GPP LOS (no ray tracing)
#   A3 vanilla ms-van3t: no coexistence module, LOS injected from Sionna, 3GPP power (the paper's vanilla case)
#   B  ms-van3t + coexistence, LOS injected from Sionna, 3GPP power
#   C  VaN3Twin: coexistence with Sionna power, delay and LOS
set -u
cfg=$1; group=$2; sim=$3; seed=$4; depth=$5; limit=${6:-14400}
name="$group/$cfg-seed$seed"; out=/workspace/ivb/runs/$name; mkdir -p "$out"
export DRJIT_LIBLLVM_PATH=/lib/x86_64-linux-gnu/libLLVM-14.so.1 CUDA_VISIBLE_DEVICES=-1 TF_CPP_MIN_LOG_LEVEL=3
SIONNA_ARGS=(--sionna=true --sionna-local-machine=true --sionna-server-ip=127.0.0.1)
# NODE_ALTITUDE sets the node (and so the 3GPP antenna) height; unset keeps the upstream 1.5 m.
ALT_ARGS=(); [[ -n ${NODE_ALTITUDE:-} ]] && ALT_ARGS=(--altitude="$NODE_ALTITUDE")

if [[ -f "$out/DONE" ]]; then echo "$name already done"; exit 0; fi

case $cfg in
  A)  bash /workspace/ivb/run_case.sh "$name" "$sim" "$seed" --interference=false "${ALT_ARGS[@]}"; code=$? ;;
  A2) bash /workspace/ivb/run_case.sh "$name" "$sim" "$seed" --interference=true "${ALT_ARGS[@]}"; code=$? ;;
  A3|B|C)
    [[ $cfg == C ]] && unset VAN3TWIN_LOS_ONLY || export VAN3TWIN_LOS_ONLY=1
    interference=true; [[ $cfg == A3 ]] && interference=false
    # The proxy replaces crashed or stalled servers. ns-3 would block forever without it, so stop
    # the run if the proxy gives up.
    /home/sim/venvs/sionna101/bin/python -u /workspace/ivb/sionna_proxy.py "$depth" "$out" > "$out/proxy.log" 2>&1 &
    prx=$!
    # A datagram sent before the proxy binds its port makes ns-3 fail with "connection refused".
    until grep -q "Proxy listening" "$out/proxy.log"; do
      kill -0 $prx 2>/dev/null || { echo "$name FAILED: proxy did not start"; exit 1; }
      sleep 0.2
    done
    timeout "$limit" bash /workspace/ivb/run_case.sh "$name" "$sim" "$seed" --interference="$interference" "${ALT_ARGS[@]}" "${SIONNA_ARGS[@]}" &
    run=$!
    died=0
    while kill -0 $run 2>/dev/null; do
      if ! kill -0 $prx 2>/dev/null; then
        died=1; pkill -x timeout; pkill -f ns3-dev-v2v-coexistence; pkill -x sumo; break
      fi
      sleep 2
    done
    wait $run; code=$?
    kill $prx 2>/dev/null; wait $prx 2>/dev/null
    [[ $died == 1 ]] && code=1
    echo "restarts=$(cat "$out/restarts.txt" 2>/dev/null | wc -l)" >> "$out/run.txt" ;;
  *) echo "unknown case $cfg"; exit 2 ;;
esac

if [[ $code == 0 ]] && grep -q "Simulation time:" "$out/ns3.log"; then
  touch "$out/DONE"; echo "$name done: $(head -1 "$out/run.txt" | cut -d' ' -f1,2)"
else
  echo "$name FAILED"; exit 1
fi
