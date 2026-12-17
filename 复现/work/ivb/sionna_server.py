#!/usr/bin/env python3
"""CPU launcher for the upstream Sionna server, using the paper's Table I settings.

Usage: sionna_server.py <max-depth> [extra server args...]
The antenna height (1.8 m in Table I, 1.5 m upstream) is replaced at load time so
the source file stays untouched.
"""
import faulthandler
import os
import signal
import sys
import types
from pathlib import Path

import drjit as dr
import mitsuba as mi

# SIGUSR1 prints the Python stacks, which is how run_one.sh records where a stalled server sits.
faulthandler.enable()
faulthandler.register(signal.SIGUSR1, all_threads=True)
if "VAN3TWIN_DRJIT_THREADS" in os.environ:
    dr.set_thread_count(int(os.environ["VAN3TWIN_DRJIT_THREADS"]))
print(f"IVB_SERVER drjit_threads={dr.thread_count()}", flush=True)

for name in ("SymbolicLoops", "SymbolicConditionals", "SymbolicCalls"):
    dr.set_flag(getattr(dr.JitFlag, name), False)
mi.set_variant("llvm_ad_mono_polarized")

ROOT = Path("/home/sim/VaN3Twin/ns-3-dev")
SCRIPT = ROOT / "src/sionna/sionna_v1_server_script.py"
SCENE = Path(os.environ.get("VAN3TWIN_SCENE", ROOT / "src/sionna/scenarios/SionnaCircleScenario/scene.xml"))
UPSTREAM_ANTENNA = '["antenna_displacement"] = [0, 0, 1.5]'
ANTENNA_Z = os.environ.get("VAN3TWIN_ANTENNA_Z", "1.8")
PAPER_ANTENNA = f'["antenna_displacement"] = [0, 0, {ANTENNA_Z}]'

source = SCRIPT.read_text()
if source.count(UPSTREAM_ANTENNA) != 1:
    sys.exit("antenna setting not found in the server script")
# Upstream's ns-3 side warns that setting velocity crashes Sionna; the server never reads Doppler.
UPSTREAM_VELOCITY = "from_sionna.velocity = [new_v_x, new_v_y, new_v_z]"
if os.environ.get("VAN3TWIN_NO_VELOCITY") == "1":
    if source.count(UPSTREAM_VELOCITY) != 1:
        sys.exit("velocity assignment not found in the server script")
    source = source.replace(UPSTREAM_VELOCITY, "pass")
# Sionna pads unused interaction slots with NONE (0), so upstream's test also calls blocked links
# LOS. A true LOS path has no interaction at all, which shows in its first slot.
UPSTREAM_LOS = "is_los = np.any(interaction_types_masked == 0)"
if os.environ.get("VAN3TWIN_FIX_LOS") == "1":
    if source.count(UPSTREAM_LOS) != 1:
        sys.exit("LOS test not found in the server script")
    source = source.replace(UPSTREAM_LOS, "is_los = np.any(interaction_types_masked[0] == 0)")
# ns-3 uses the node height as the antenna height for the 3GPP models, while the server puts the
# mesh centre there. With this set the mesh sits one antenna offset lower, and the ray-traced
# antenna ends up at the node height.
UPSTREAM_Z = "new_z = float(parts[3]) + 0"
if os.environ.get("VAN3TWIN_NODE_Z_IS_ANTENNA") == "1":
    if source.count(UPSTREAM_Z) != 1:
        sys.exit("height parsing not found in the server script")
    source = source.replace(UPSTREAM_Z, f"new_z = float(parts[3]) - {ANTENNA_Z}")

server = types.ModuleType("sionna_server")
server.__file__ = str(SCRIPT)
exec(compile(source.replace(UPSTREAM_ANTENNA, PAPER_ANTENNA), str(SCRIPT), "exec"), server.__dict__)
# Fail on a busy port instead of killing whichever process holds it.
server.kill_process_using_port = lambda port, verbose=False: None

sys.argv = [str(SCRIPT), "--path-to-xml-scenario", str(SCENE), "--local-machine",
            "--port", "8103", "--gpu", "0", "--max-depth", sys.argv[1],
            # Explicit integers: the upstream defaults (1e4) are floats, which Sionna rejects.
            "--max-num-paths-per-src", "10000", "--samples-per-src", "10000",
            "--time-checker", *sys.argv[2:]]
print(f"IVB_SERVER antenna={ANTENNA_Z}m argv=" + " ".join(sys.argv[1:]), flush=True)
server.main()
