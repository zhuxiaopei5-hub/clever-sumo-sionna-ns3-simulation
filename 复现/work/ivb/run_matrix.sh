#!/usr/bin/env bash
# On the host: run the Section IV-B matrix. Finished cases are skipped, so it can be re-run.
# Baselines run first, then B and C in parallel containers (fixed ports need separate
# network namespaces), then one seed of each at 5 interactions.
set -u
SIM=50
RUN="bash /workspace/ivb/run_one.sh"

for seed in 1 2 3; do
  for cfg in A A2; do
    podman exec van3twin-ivb $RUN "$cfg" d3-50s "$SIM" "$seed" 3
  done
done

lane() {
  local cfg=$1 ctr=$2 seed
  for seed in 1 2 3; do
    podman exec "$ctr" $RUN "$cfg" d3-50s "$SIM" "$seed" 3
  done
  podman exec "$ctr" $RUN "$cfg" d5-50s "$SIM" 1 5
}

lane B van3twin-ivb-b &
lane C van3twin-ivb-c &
wait
echo matrix-finished
