#!/usr/bin/env python3
"""Validate geometry against saved traffic states before interpreting new radio results."""
from collections import Counter, defaultdict
import json
import math
import os
from pathlib import Path
import sys

os.environ.setdefault('DRJIT_LIBLLVM_PATH','/lib/x86_64-linux-gnu/libLLVM-14.so.1')
os.environ['CUDA_VISIBLE_DEVICES']='-1'
import drjit as dr
import mitsuba as mi
dr.set_thread_count(2)
mi.set_variant('llvm_ad_mono_polarized')
from sionna.rt import load_scene
from geometry import classify

HERE=Path(__file__).resolve().parent
project=HERE/'scene-inputs/urban-nlosv'
geometry=json.loads((project/'vehicle_geometry.json').read_text())
scene=load_scene(str(project/'sionna/scene.xml'),merge_shapes_exclude_regex='car')
materials={name:obj.radio_material.name for name,obj in scene.objects.items() if 'car_' not in name}
assert materials and all('concrete' in value for value in materials.values()),materials
snapshots=HERE.parent/'dr/runs/main-final-50s/C-seed1/geometry_snapshots.jsonl'
states=[]
with snapshots.open() as f:
    for line in f:
        d=json.loads(line)
        if len(d['positions'])==20 and d['epoch']%40==0:states.append(d)
counts=Counter(); pair_counts=defaultdict(Counter); max_error=0.
for state in states:
    antennas={}
    for i,p in state['positions'].items():
        g=geometry[i]; angle=math.radians(p['angle'])
        center=[p['x']-g['length']/2*math.sin(angle),p['y']-g['length']/2*math.cos(angle),g['height']/2]
        obj=scene.get(f'car_{i}');obj.orientation=[math.radians((90-p['angle'])%360),0,0];obj.position=center
        box=obj.mi_shape.bbox()
        max_error=max(max_error,abs(float(box.min[2])),abs(float(box.max[2])-g['height']))
        antennas[i]=[p['x'],p['y'],g['antenna_height']]
    for tx in range(1,21,2):
        for rx in range(tx+2,21,2):
            result=classify(scene,antennas[str(tx)],antennas[str(rx)],(tx,rx))
            counts[result['classification']]+=1;pair_counts[f'veh{tx}->veh{rx}'][result['classification']]+=1
assert max_error<1e-3,max_error
assert counts['NLOSv']>0,counts
out={'traffic_states_sampled':len(states),'NR_link_classifications':dict(counts),
     'body_ground_height_max_error_m':max_error,'static_materials':materials,
     'NR_links_with_vehicle_blockage':{k:dict(v) for k,v in pair_counts.items() if v['NLOSv']},
     'note':'Offline direct-segment geometry validation on saved traffic states; not a radio-performance result or exact time-duration estimate.'}
path=HERE/'results/urban-geometry-validation.json';path.parent.mkdir(exist_ok=True)
path.write_text(json.dumps(out,indent=2)+'\n');print(json.dumps(out,indent=2))
