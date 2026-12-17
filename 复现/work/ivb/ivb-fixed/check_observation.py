#!/usr/bin/env python3
"""Compare reception outputs with all observation code enabled and disabled."""
import argparse
import hashlib
import json
from pathlib import Path
import subprocess
import sys

HERE=Path(__file__).resolve().parent
p=argparse.ArgumentParser(); p.add_argument('case',choices=['A2','C']); args=p.parse_args()
base=HERE/'runs/observation-final'/args.case
for mode in ('on','off'):
    cmd=[sys.executable,str(HERE/'run_diagnostics.py'),args.case,str(base/mode),'--sim-time','6']
    if mode=='off':cmd+=['--no-diagnostics']
    subprocess.run(cmd,check=True)
hashes={}
for name in ('rx.csv','prr_11p.csv','prr_nrv2x.csv'):
    digests={mode:hashlib.sha256((base/mode/name).read_bytes()).hexdigest() for mode in ('on','off')}
    if digests['on']!=digests['off']:raise ValueError(f'Observation changed {name}: {digests}')
    hashes[name]=digests
out=HERE/f'results/observation-{args.case}.json';out.parent.mkdir(exist_ok=True)
out.write_text(json.dumps({'case':args.case,'all_equal':True,'files':hashes},indent=2)+'\n')
print(out,flush=True)
