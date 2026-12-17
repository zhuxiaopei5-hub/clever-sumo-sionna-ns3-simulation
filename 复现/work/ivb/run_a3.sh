#!/usr/bin/env bash
# On the host: run the paper's vanilla ms-van3t case (A3) in three lanes, with the same corrected
# settings as run_matrix_fixed.sh. Finished cases are skipped, so it can be re-run.
set -u
FIXES=(-e NODE_ALTITUDE=1.8 -e VAN3TWIN_ANTENNA_Z=1.05 -e VAN3TWIN_NODE_Z_IS_ANTENNA=1
       -e VAN3TWIN_FIX_LOS=1 -e VAN3TWIN_NO_VELOCITY=1)
RUN="bash /workspace/ivb/run_one.sh A3 ${1:-fix-d3-50s} ${2:-50}"

seed=1
for container in van3twin-ivb van3twin-ivb-b van3twin-ivb-c; do
  podman exec "${FIXES[@]}" "$container" $RUN "$seed" 3 86400 &
  seed=$((seed + 1))
done
wait
echo a3-finished
