#!/usr/bin/env python3
"""Serial cases within one container; different containers can run in parallel."""
import argparse
from pathlib import Path
import subprocess
import sys

HERE = Path(__file__).resolve().parent
p = argparse.ArgumentParser()
p.add_argument('case', choices=['B', 'C'])
p.add_argument('output', type=Path)
p.add_argument('--seeds', default='1,2,3')
p.add_argument('--sim-time', type=float, default=50)
p.add_argument('--project', type=Path)
p.add_argument('--binary', type=Path)
args = p.parse_args()
for seed in args.seeds.split(','):
    out = args.output / f'{args.case}-seed{int(seed)}'
    if (out / 'DONE').exists():
        print(f'Already complete: {out}', flush=True)
        continue
    cmd = [sys.executable, str(HERE / 'run_diagnostics.py'), args.case, str(out),
           '--seed', seed, '--sim-time', str(args.sim_time)]
    if args.project:
        cmd += ['--project', str(args.project)]
    if args.binary:
        cmd += ['--binary', str(args.binary)]
    subprocess.run(cmd, check=True)
