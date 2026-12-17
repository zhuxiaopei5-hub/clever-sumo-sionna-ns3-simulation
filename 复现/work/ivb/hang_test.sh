#!/usr/bin/env bash
# On the host: compare Dr.Jit thread counts on case C, seed 1, to see which ones deadlock.
set -u
RUN="bash /workspace/ivb/run_one.sh C"
podman exec -e STALL_LIMIT=120 van3twin-ivb-b $RUN hang-default 50 1 3 5400 &
podman exec -e STALL_LIMIT=120 -e VAN3TWIN_DRJIT_THREADS=8 van3twin-ivb-c $RUN hang-t8 50 1 3 5400 &
podman exec -e STALL_LIMIT=120 -e VAN3TWIN_DRJIT_THREADS=1 van3twin-ivb $RUN hang-t1 50 1 3 5400 &
wait
echo hang-test-finished
