#!/usr/bin/env python3
"""Add a LOS-only Sionna mode for the Section IV-B "ms-van3t + coexistence" case.

With VAN3TWIN_LOS_ONLY set, Sionna supplies only the LOS/NLOS decision. Power,
delay and fading stay on the ns-3 models. Without it, behaviour is unchanged.
"""
import sys
from pathlib import Path

src = Path(sys.argv[1])
MARKER = "VAN3TWIN_LOS_ONLY"
HELPER = (
    "\n// IV-B experiment patch: Sionna provides only the LOS decision when set.\n"
    "static bool\n"
    "SionnaLosOnly ()\n"
    "{\n"
    f'  static const bool losOnly = std::getenv ("{MARKER}") != nullptr;\n'
    "  return losOnly;\n"
    "}\n"
)
EDITS = {
    "propagation/model/propagation-loss-model.cc": (
        "namespace ns3 {",
        [("double self = m_sionna && power_sionna != txPowerDbm ? power_sionna : power_ns3;",
          "double self = m_sionna && !SionnaLosOnly () && power_sionna != txPowerDbm ? power_sionna : power_ns3;")],
    ),
    "propagation/model/propagation-delay-model.cc": (
        "namespace ns3 {",
        [("seconds = m_sionna ? sionna_delay : ns3_delay;",
          "seconds = m_sionna && !SionnaLosOnly () ? sionna_delay : ns3_delay;")],
    ),
    "spectrum/model/three-gpp-spectrum-propagation-loss-model.cc": (
        "namespace ns3 {",
        [("if (!sionnaHelper.GetSionna())", "if (!sionnaHelper.GetSionna() || SionnaLosOnly ())")],
    ),
    # The compiled copy; automotive/propagation-extended/ is not in any CMakeLists.
    "propagation/model/cni-urbanmicrocell-propagation-loss-model.cc": (
        "namespace ns3 {",
        [("if ((r <= plos) or (m_isLosEnabled)) ",
          "if (SionnaLosOnly () ? sionna_los : ((r <= plos) or (m_isLosEnabled))) ")],
    ),
}

patched = {}
for name, (anchor, replacements) in EDITS.items():
    text = (src / name).read_text()
    if MARKER in text:
        print("already patched", name)
        continue
    if text.count(anchor) != 1:
        sys.exit(f"{name}: anchor found {text.count(anchor)} times")
    text = text.replace(anchor, HELPER + "\n" + anchor)
    text = "#include <cstdlib>\n" + text
    for old, new in replacements:
        if text.count(old) != 1:
            sys.exit(f"{name}: {old!r} found {text.count(old)} times")
        text = text.replace(old, new)
    patched[name] = text

for name, text in patched.items():
    (src / name).write_text(text)
    print("patched", name)
