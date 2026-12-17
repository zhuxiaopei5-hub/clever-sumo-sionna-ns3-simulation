"""Shared setup for the custom-scene tools: CPU Mitsuba variant and project file parsing."""
import os
import re
import xml.etree.ElementTree as ET

os.environ.setdefault("DRJIT_LIBLLVM_PATH", "/lib/x86_64-linux-gnu/libLLVM-14.so.1")
os.environ.setdefault("CUDA_VISIBLE_DEVICES", "-1")
os.environ.setdefault("TF_CPP_MIN_LOG_LEVEL", "3")

import drjit as dr  # noqa: E402
import mitsuba as mi  # noqa: E402

for name in ("SymbolicLoops", "SymbolicConditionals", "SymbolicCalls"):
    dr.set_flag(getattr(dr.JitFlag, name), False)
mi.set_variant("llvm_ad_mono_polarized")


def read_vehicles(rou_path):
    """Return {numeric id: vType} from a .rou.xml, enforcing what the ns-3 example requires."""
    root = ET.parse(rou_path).getroot()
    if root.findall(".//flow") or root.findall(".//trip"):
        raise SystemExit("use explicit <vehicle> entries: the example only counts <vehicle>")
    vehicles = {}
    for vehicle in root.iter("vehicle"):
        match = re.fullmatch(r"veh(\d+)", vehicle.get("id"))
        if not match:
            raise SystemExit(f"vehicle id must look like veh1, got {vehicle.get('id')}")
        vehicles[int(match[1])] = vehicle.get("type", "DEFAULT_VEHTYPE")
    expected = list(range(1, len(vehicles) + 1))
    if sorted(vehicles) != expected:
        raise SystemExit(f"vehicle ids must be continuous veh1..veh{len(vehicles)}")
    if len(vehicles) > 255:
        raise SystemExit("the example loops with a uint8_t counter: at most 255 vehicles")
    return vehicles
