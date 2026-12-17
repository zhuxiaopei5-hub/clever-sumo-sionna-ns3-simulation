#!/usr/bin/env python3
"""Exercise actual triangle intersections using the installed Sionna/Mitsuba stack."""
import json
from pathlib import Path
import shutil
import mitsuba as mi
mi.set_variant('llvm_ad_mono_polarized')
from sionna.rt import load_scene
from geometry import classify, count_nonzero_paths

assert count_nonzero_paths({'path_coefficients': [[0, 0, 0]]}) == 0
assert count_nonzero_paths({'path_coefficients': [[1+0j, 0, complex('nan'), 2j]]}) == 2
assert count_nonzero_paths({'path_coefficients': [[1, -1, 0]]}) == 2

here = Path(__file__).resolve().parent
scene = load_scene(str(here / 'blockage-scene/sionna/scene.xml'), merge_shapes_exclude_regex='car')
scene.get('car_1').position = [-10, 0, .75]
scene.get('car_3').position = [10, 0, .75]
scene.get('car_2').position = [0, 0, 1.5]
start, end = [-10, 0, 1.8], [10, 0, 1.8]
blocked = classify(scene, start, end, endpoints=(1, 3))
assert blocked['classification'] == 'NLOSv' and blocked['blockers'] == [2], blocked
scene.get('car_2').position = [0, 10, 1.5]
clear = classify(scene, start, end, endpoints=(1, 3))
assert clear['classification'] == 'LOS', clear
unit = here / 'geometry-test-scene'
unit.mkdir(exist_ok=True)
shutil.copy2(here / 'blockage-scene/templates/truck.ply', unit / 'building.ply')
(unit / 'scene.xml').write_text('''<scene version="2.1.0">
<bsdf type="diffuse" id="mat-itu_concrete" name="mat-itu_concrete"/>
<shape type="ply" id="mesh-Building" name="mesh-Building">
<string name="filename" value="building.ply"/><ref id="mat-itu_concrete" name="bsdf"/>
</shape></scene>''')
static_scene = load_scene(str(unit / 'scene.xml'))
static = classify(static_scene, start, end)
assert static['classification'] == 'NLOS-static' and not static['blockers'], static
results = {'vehicle_blocked': blocked, 'truck_moved_clear': clear, 'static_building': static,
           'nested_zero_padded_path_counts': 'passed', 'audit_version': 2}
(here / 'results/geometry-tests.json').write_text(json.dumps(results, indent=2) + '\n')
print(json.dumps(results, indent=2))
