import importlib.util
import sys
from pathlib import Path

import drjit as dr
import mitsuba as mi

for name in ("SymbolicLoops", "SymbolicConditionals", "SymbolicCalls"):
    dr.set_flag(getattr(dr.JitFlag, name), False)

mi.set_variant("llvm_ad_mono_polarized")

root = Path("/home/sim/VaN3Twin/ns-3-dev")
script = root / "src/sionna/sionna_v1_server_script.py"
scene = root / "src/sionna/scenarios/SionnaCircleScenario/scene.xml"

spec = importlib.util.spec_from_file_location("sionna_server", script)
server = importlib.util.module_from_spec(spec)
spec.loader.exec_module(server)

# 端口被占用时让绑定失败，不主动结束其他进程
server.kill_process_using_port = lambda port, verbose=False: None

sys.argv = [
    str(script),
    "--path-to-xml-scenario", str(scene),
    "--local-machine",
    "--port", "8103",
    "--max-depth", "1",
    "--max-num-paths-per-src", "1000",
    "--samples-per-src", "1000",
    "--disable-diffuse-reflection",
    "--disable-refraction",
    "--verbose",
]

server.main()
