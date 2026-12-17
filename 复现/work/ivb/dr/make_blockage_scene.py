#!/usr/bin/env python3
"""Create a controlled six-vehicle scene with a truck repeatedly crossing parked V2V links."""
import json
import argparse
import os
import re
import subprocess
from pathlib import Path
import sys

HERE = Path(__file__).resolve().parent
p = argparse.ArgumentParser(); p.add_argument('project', type=Path)
p.add_argument('--reflection-wall', action='store_true'); args = p.parse_args()
project = args.project.resolve()
os.environ['PATH'] = '/home/sim/venvs/sumo118/bin:' + os.environ['PATH']
os.environ['SUMO_HOME'] = '/home/sim/venvs/sumo118/lib/python3.10/site-packages/sumo'
if project.exists():
    raise SystemExit(f'Refusing to overwrite {project}')
static, sumo, templates = [project / s for s in ('static', 'sumo', 'templates')]
for p in (static, sumo, templates):
    p.mkdir(parents=True)


def ply(path, vertices, faces):
    path.write_text(f'ply\nformat ascii 1.0\nelement vertex {len(vertices)}\nproperty float x\n'
        f'property float y\nproperty float z\nelement face {len(faces)}\n'
        'property list uchar int vertex_indices\nend_header\n' +
        ''.join(' '.join(map(str, v)) + '\n' for v in vertices) +
        ''.join(f'{len(f)} ' + ' '.join(map(str, f)) + '\n' for f in faces))


def box(path, length, width, height, center=(0, 0, 0)):
    vertices = [(x + center[0], y + center[1], z + center[2]) for z in (0, height)
                for x, y in ((-length/2, -width/2), (length/2, -width/2),
                              (length/2, width/2), (-length/2, width/2))]
    quads = [(0, 3, 2, 1), (4, 5, 6, 7)] + [(i, (i+1)%4, (i+1)%4+4, i+4) for i in range(4)]
    faces = [t for a, b, c, d in quads for t in ((a, b, c), (a, c, d))]
    ply(path, vertices, faces)


ply(static / 'Ground-itu_concrete.ply', [(-40,-60,0),(240,-60,0),(240,140,0),(-40,140,0)],
    [(0,1,2),(0,2,3)])
box(templates / 'car.ply', 4.4, 1.8, 1.5)
box(templates / 'truck.ply', 7, 2.4, 3)
if args.reflection_wall:
    # Outside the truck loop (maximum y about 34 m); does not obstruct the direct V2V line.
    box(static / 'Wall-itu_concrete.ply', 240, 1, 8, center=(100, 45, 0))
(sumo / 'nodes.xml').write_text('''<nodes>
<node id="sw" x="0" y="0" type="priority"/><node id="se" x="200" y="0" type="priority"/>
<node id="ne" x="200" y="100" type="priority"/><node id="nw" x="0" y="100" type="priority"/>
<node id="a" x="95" y="-30" type="priority"/><node id="b" x="95" y="30" type="priority"/>
<node id="c" x="110" y="30" type="priority"/><node id="d" x="110" y="-30" type="priority"/>
</nodes>''')
(sumo / 'edges.xml').write_text('''<edges>
<edge id="s" from="sw" to="se" speed="10"/><edge id="e" from="se" to="ne" speed="10"/>
<edge id="n" from="ne" to="nw" speed="10"/><edge id="w" from="nw" to="sw" speed="10"/>
<edge id="up" from="a" to="b" speed="6"/><edge id="right" from="b" to="c" speed="6"/>
<edge id="down" from="c" to="d" speed="6"/><edge id="left" from="d" to="a" speed="6"/>
</edges>''')
subprocess.run(['netconvert', '--node-files', str(sumo / 'nodes.xml'), '--edge-files', str(sumo / 'edges.xml'),
    '--offset.disable-normalization', 'true', '--no-turnarounds', 'true', '-o', str(sumo / 'map.net.xml')], check=True)
net = sumo / 'map.net.xml'
location = ('<location netOffset="-394175.96,-4989734.74" convBoundary="0,-30,200,100" '
    'origBoundary="7.65,45.05,7.68,45.08" '
    'projParameter="+proj=utm +zone=32 +ellps=WGS84 +datum=WGS84 +units=m +no_defs"/>')
net.write_text(re.sub(r'<location [^>]*/>', location, net.read_text()))
vehicles = []
for i, position in ((1, 40), (2, 0), (3, 140), (4, 10), (5, 190), (6, 170)):
    if i == 2:
        vehicles.append('<vehicle id="veh2" type="Truck" depart="0" route="cross" departPos="10" departSpeed="6"/>')
    else:
        vehicles.append(f'<vehicle id="veh{i}" type="Car" depart="0" route="ring" departPos="{position}" '
            f'departSpeed="0"><stop lane="s_0" endPos="{position + .1}" duration="100"/></vehicle>')
(sumo / 'cars.rou.xml').write_text('''<routes>
<vType id="Car" accel="3" decel="6" length="4.4" width="1.8" height="1.5" maxSpeed="10" sigma="0"/>
<vType id="Truck" accel="3" decel="6" length="7" width="2.4" height="3" maxSpeed="6" sigma="0"/>
<route id="ring" edges="s e n w" repeat="50"/>
<route id="cross" edges="up right down left" repeat="50"/>
''' + '\n'.join(vehicles) + '\n</routes>')
(sumo / 'map.sumo.cfg').write_text('''<configuration>
<input><net-file value="map.net.xml"/><route-files value="cars.rou.xml"/></input>
<time><begin value="0"/><end value="120"/><step-length value="0.01"/></time>
</configuration>''')
(project / 'antennas.json').write_text(json.dumps({'2': {'height': 3.3, 'offset': 1.8}}, indent=2) + '\n')
subprocess.run([sys.executable, str(HERE.parent.parent / 'custom-scene/make_scene.py'), str(project),
    '--default', str(templates / 'car.ply'), '--type', f'Truck={templates / "truck.ply"}'], check=True)
print(project)
