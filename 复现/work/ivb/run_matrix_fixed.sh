#!/usr/bin/env bash
# On the host: run the Section IV-B matrix with the corrected LOS test and antenna height, under
# the crash-recovering proxy. Finished cases are skipped, so it can be re-run.
# Three lanes, because four left about 1 GB of free memory next to the desktop applications.
# Usage: run_matrix_fixed.sh [group-prefix, default fix]; a new prefix runs everything again.
set -u
PREFIX=${1:-fix}
SIM=50
LIMIT=86400
FIXES=(-e NODE_ALTITUDE=1.8 -e VAN3TWIN_ANTENNA_Z=1.05 -e VAN3TWIN_NODE_Z_IS_ANTENNA=1
       -e VAN3TWIN_FIX_LOS=1 -e VAN3TWIN_NO_VELOCITY=1)
RUN="bash /workspace/ivb/run_one.sh"

for seed in 1 2 3; do
  for cfg in A A2; do
    podman exec "${FIXES[@]}" van3twin-ivb $RUN "$cfg" "$PREFIX-d3-50s" "$SIM" "$seed" 3
  done
done

queue=$(mktemp)
printf '%s\n' "C 1 3" "B 1 3" "C 2 3" "B 2 3" "C 3 3" "B 3 3" "C 1 5" "B 1 5" > "$queue"
worker() {
  local cfg seed depth
  while read -r cfg seed depth < <(flock "$queue.lock" sh -c 'head -1 "$0"; sed -i 1d "$0"' "$queue") && [[ -n $cfg ]]; do
    podman exec "${FIXES[@]}" "$1" $RUN "$cfg" "$PREFIX-d$depth-50s" "$SIM" "$seed" "$depth" "$LIMIT"
  done
}
for container in van3twin-ivb van3twin-ivb-b van3twin-ivb-c; do worker "$container" & done
wait
rm -f "$queue" "$queue.lock"
echo matrix-finished
