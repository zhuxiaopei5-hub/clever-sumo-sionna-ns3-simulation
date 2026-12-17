#!/usr/bin/env bash
# Inside a van3twin-ivb container: run one case on a custom project, without touching the source tree.
# Usage: run_custom.sh <project-dir> <A|A2|B|C> <run-name> <sim-time> <seed> <max-depth> [limit-seconds]
# ALTITUDE is the node height, which is the antenna height everywhere; the vehicle mesh centre sits
# ANTENNA metres below it, so use ANTENNA = ALTITUDE - vehicle height / 2.
# The example reads its SUMO files relative to its working directory, so it runs from a
# directory whose src/automotive/examples/sumo_files_v2v_map links to <project>/sumo.
set -u
project=$(realpath "$1"); cfg=$2; name=$3; sim=$4; seed=$5; depth=$6; limit=${7:-14400}
ALTITUDE=${ALTITUDE:-1.8}; ANTENNA=${ANTENNA:-1.05}; STALL_LIMIT=${STALL_LIMIT:-300}
out=$project/runs/$name; mkdir -p "$out"
cwd=$project/.cwd/src/automotive/examples; mkdir -p "$cwd"
ln -sfn "$project/sumo" "$cwd/sumo_files_v2v_map"
BIN=/home/sim/VaN3Twin/ns-3-dev/build/src/automotive/examples/ns3-dev-v2v-coexistence-80211p-nrv2x-optimized
export LD_LIBRARY_PATH=/home/sim/VaN3Twin/ns-3-dev/build/lib:${LD_LIBRARY_PATH:-}
export DRJIT_LIBLLVM_PATH=/lib/x86_64-linux-gnu/libLLVM-14.so.1 CUDA_VISIBLE_DEVICES=-1 TF_CPP_MIN_LOG_LEVEL=3
ARGS=(--sim-time="$sim" --RngRun="$seed" --rx-log="$out/rx.csv" --prr-prefix="$out/prr"
      --altitude="$ALTITUDE")

run_ns3() { (cd "$project/.cwd" && timeout "$limit" "$BIN" "${ARGS[@]}" "$@" > "$out/ns3.log" 2>&1); }

case $cfg in
  A)  run_ns3 --interference=false; code=$? ;;
  A2) run_ns3 --interference=true; code=$? ;;
  B|C)
    [[ $cfg == B ]] && export VAN3TWIN_LOS_ONLY=1 || unset VAN3TWIN_LOS_ONLY
    export VAN3TWIN_SCENE=$project/sionna/scene.xml VAN3TWIN_ANTENNA_Z=$ANTENNA STALL_LIMIT
    export VAN3TWIN_NODE_Z_IS_ANTENNA=1 VAN3TWIN_FIX_LOS=1 VAN3TWIN_NO_VELOCITY=1
    # The proxy replaces crashed or stalled servers and lists each restart in restarts.txt.
    /home/sim/venvs/sionna101/bin/python -u /workspace/ivb/sionna_proxy.py "$depth" "$out" > "$out/proxy.log" 2>&1 &
    prx=$!
    until grep -q "Proxy listening" "$out/proxy.log"; do
      kill -0 $prx 2>/dev/null || { echo "proxy failed, see $out/proxy.log"; exit 1; }
      sleep 0.2
    done
    run_ns3 --interference=true --sionna=true --sionna-local-machine=true --sionna-server-ip=127.0.0.1 &
    run=$!
    code=
    while kill -0 $run 2>/dev/null; do
      if ! kill -0 $prx 2>/dev/null; then
        echo "proxy gave up, see $out/proxy.log and $out/restarts.txt"; code=1
        pkill -f ns3-dev-v2v-coexistence; pkill -x sumo; break
      fi
      sleep 2
    done
    wait $run; code=${code:-$?}
    kill $prx 2>/dev/null; wait $prx 2>/dev/null ;;
  *) echo "unknown case $cfg"; exit 2 ;;
esac

if [[ $code == 0 ]] && grep -q "Simulation time:" "$out/ns3.log"; then
  touch "$out/DONE"; echo "$name done"
else
  echo "$name FAILED (code $code), see $out/ns3.log"; exit 1
fi
