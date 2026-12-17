#!/usr/bin/env python3
"""Reuse the verified launcher, adding exact-scene geometric diagnostics."""
from pathlib import Path
import sys

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
launcher = HERE.parent / 'sionna_server.py'
source = launcher.read_text()
anchor = 'server = types.ModuleType("sionna_server")'
assert source.count(anchor) == 1
source = source.replace(anchor, '''
import json
ivb_offsets = json.loads(os.environ.get("IVB_ANTENNA_OFFSETS", "{}"))
def ivb_antenna_z(car_id):
    return float(ivb_offsets.get(str(car_id), ANTENNA_Z))
if ivb_offsets:
    source = source.replace(f"new_z = float(parts[3]) - {ANTENNA_Z}",
        "new_z = float(parts[3]) - ivb_antenna_z(car)")
    source = source.replace('sionna_structure["antenna_displacement"][2]',
        'ivb_antenna_z(car_id)')
    source = source.replace('np.array(sionna_structure["antenna_displacement"])',
        'np.array([0, 0, ivb_antenna_z(car_id)])')
''' + anchor)
source = source.replace('server.__file__ = str(SCRIPT)',
    'server.__file__ = str(SCRIPT)\nserver.ivb_antenna_z = ivb_antenna_z')
assert source.count('server.main()') == 1
source = source.replace('server.main()', 'from geometry import install\ninstall(server)\nserver.main()')
exec(compile(source, str(launcher), 'exec'))
