#!/usr/bin/env python3
"""Add --altitude to the coexistence example. The default keeps the upstream 1.5 m.

Usage: patch_altitude.py <ns-3-dev directory>
"""
import sys
from pathlib import Path

path = Path(sys.argv[1]) / "src/automotive/examples/v2v-coexistence-80211p-nrv2x.cc"
source = path.read_text()
if '"altitude"' in source:
    sys.exit("already patched")
replacements = [
    ('  cmd.AddValue ("sim-time",',
     '  double altitude = 1.5;\n'
     '  cmd.AddValue ("altitude", "Node height, also the height of the vehicle mesh centre [m]", altitude);\n'
     '  cmd.AddValue ("sim-time",'),
    ('  sumoClient->SetAttribute ("SumoConfigPath",',
     '  sumoClient->SetAttribute ("Altitude", DoubleValue (altitude));\n'
     '  sumoClient->SetAttribute ("SumoConfigPath",'),
]
for old, new in replacements:
    if source.count(old) != 1:
        sys.exit(f"anchor not found: {old}")
    source = source.replace(old, new)
path.write_text(source)
print("patched", path)
