#!/usr/bin/env python3
"""Mirror the traffic-only TraCI stepping and verify all entry times against ns-3."""
import argparse
import hashlib
import json
from pathlib import Path
import re
import sys

SUMO_HOME = Path('/home/sim/venvs/sumo118/lib/python3.10/site-packages/sumo')
sys.path.insert(0, str(SUMO_HOME / 'tools'))
import traci

p = argparse.ArgumentParser(); p.add_argument('--reference', type=Path, required=True)
p.add_argument('--output', type=Path, required=True); p.add_argument('--sim-time', type=float, default=50)
args = p.parse_args()
root = Path('/home/sim/VaN3Twin/ns-3-dev/src/automotive/examples/sumo_files_v2v_map')
cmd = [str(SUMO_HOME / 'bin/sumo'), '-c', str(root / 'map.sumo.cfg'), '--step-length', '.01',
       '--seed', '10', '--no-warnings', '--no-step-log', 'true', '--start', '--quit-on-end']
traci.start(cmd, label='lifecycle-replay', stdout=sys.stderr)
connection = traci.getConnection('lifecycle-replay')
vehicles = {}
try:
    for step in range(round(args.sim_time * 100)):
        ns_time = step * 10_000_000
        # SumoSetup invokes simulationStep(0) at ns-3 time 0; later calls use Now()+0.01.
        connection.simulationStep(0 if step == 0 else step / 100 + .01)
        for v in connection.simulation.getDepartedIDList():
            vehicles[v] = {'enter_ns': ns_time, 'leave_ns': None}
        for v in connection.simulation.getArrivedIDList():
            vehicles[v]['leave_ns'] = ns_time
finally:
    connection.close()
reference = dict((v, int(t) * 1000) for v, t in re.findall(
    r'Vehicle entering in the simulation: (veh\d+) at time (\d+)',
    (args.reference / 'ns3.log').read_text()))
assert set(reference) == set(vehicles), (reference.keys(), vehicles.keys())
assert all(reference[v] == row['enter_ns'] for v, row in vehicles.items()), (reference, vehicles)
metadata = json.loads((args.reference / 'metadata.json').read_text())
data = {'vehicles': vehicles, 'entries_match_reference': True, 'reference': str(args.reference),
    'seed': 10, 'step_seconds': .01, 'sim_time': args.sim_time, 'sumo_version': metadata['sumo_version'],
    'input_sha256': {n: hashlib.sha256((root / n).read_bytes()).hexdigest()
                     for n in ('map.net.xml', 'cars.rou.xml', 'map.sumo.cfg')},
    'method': 'traffic-only replay with the same SUMO binary, seed, input and TraciClient stepping; this V2V example does not control traffic'}
args.output.parent.mkdir(parents=True, exist_ok=True)
args.output.write_text(json.dumps(data, indent=2) + '\n')
print(json.dumps({v: r for v, r in vehicles.items() if r['leave_ns'] is not None}, indent=2))
