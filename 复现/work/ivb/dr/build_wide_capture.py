#!/usr/bin/env python3
"""Build a separate executable with a configurable capture bound; preserve the original target."""
import argparse
import hashlib
import json
from pathlib import Path
import shlex
import subprocess

HERE = Path(__file__).resolve().parent
ROOT = Path('/home/sim/VaN3Twin/ns-3-dev')
source_path = ROOT / 'src/automotive/examples/v2v-coexistence-80211p-nrv2x.cc'
source = source_path.read_text()
p = argparse.ArgumentParser(); p.add_argument('--max-loss-db', type=int, default=350)
args = p.parse_args()
anchor = 'SetAttribute ("MaxLossDb", DoubleValue(120.0));'
assert source.count(anchor) == 1
source = source.replace(anchor, f'SetAttribute ("MaxLossDb", DoubleValue({args.max_loss_db}.0));')
source = source.replace('#include "../model/TxTracker/ivb-diagnostics.h"', '#include "ivb-diagnostics.h"')
path = HERE / f'wide_capture_{args.max_loss_db}.cc'
path.write_text(source)
obj = HERE / f'wide_capture_{args.max_loss_db}.o'
binary = HERE / f'ns3-ivb-wide-capture-{args.max_loss_db}'
database = json.loads((ROOT / 'cmake-cache/compile_commands.json').read_text())
entry = next(e for e in database if e['file'] == str(source_path))
compile_command = shlex.split(entry['command'])
old_object = compile_command[compile_command.index('-o') + 1]
compile_command[compile_command.index('-o') + 1] = str(obj)
compile_command[compile_command.index('-c') + 1] = str(path)
commands = subprocess.check_output(['ninja', '-C', str(ROOT / 'cmake-cache'), '-t', 'commands',
                                   'v2v-coexistence-80211p-nrv2x'], text=True)
link = commands.splitlines()[-1]
assert link.startswith(': && ') and link.endswith(' && :')
link_command = shlex.split(link[len(': && '):-len(' && :')])
assert old_object in link_command
link_command[link_command.index(old_object)] = str(obj)
link_command[link_command.index('-o') + 1] = str(binary)
with (HERE / 'build-wide.log').open('w') as log:
    subprocess.run(compile_command, cwd=entry['directory'], check=True, stdout=log, stderr=subprocess.STDOUT)
    subprocess.run(link_command, cwd=entry['directory'], check=True, stdout=log, stderr=subprocess.STDOUT)
(HERE / f'wide-capture-{args.max_loss_db}-build.json').write_text(json.dumps({
    'source': str(path), 'source_sha256': hashlib.sha256(path.read_bytes()).hexdigest(),
    'binary': str(binary), 'binary_sha256': hashlib.sha256(binary.read_bytes()).hexdigest(),
    'max_loss_db': args.max_loss_db, 'original_max_loss_db': 120,
    'compile_command': compile_command, 'link_command': link_command}, indent=2) + '\n')
print(binary)
