#!/usr/bin/env bash
# Usage (inside van3twin-ivb): run_case.sh <out-name> <sim-time> <rng-run> [extra ns-3 args...]
set -u
name=$1; sim=$2; rng=$3; shift 3
out=/workspace/ivb/runs/$name; mkdir -p "$out"; rm -f "$out"/*.csv
echo "started $(date +%T)" > "$out/run.txt"
cd /home/sim/VaN3Twin/ns-3-dev
start=$(date +%s)
build/src/automotive/examples/ns3-dev-v2v-coexistence-80211p-nrv2x-optimized \
  --sim-time="$sim" --RngRun="$rng" --rx-log="$out/rx.csv" --prr-prefix="$out/prr" "$@" > "$out/ns3.log" 2>&1
code=$?
echo "exit=$code wall=$(( $(date +%s)-start ))s args: sim=$sim rng=$rng $*" | tee "$out/run.txt"
