#!/usr/bin/env python3
"""One role per container; three containers jointly execute the revised formal matrix."""
import argparse
from pathlib import Path
import subprocess
import sys

HERE=Path(__file__).resolve().parent
p=argparse.ArgumentParser();p.add_argument('case',choices=['A3','B','C'])
p.add_argument('--seeds',default='1,2,3');args=p.parse_args()
for group,project in [('native-d5',None),('urban-nlosv-d5',HERE/'scene-inputs/urban-nlosv')]:
    for seed in args.seeds.split(','):
        out=HERE/f'runs/{group}/{args.case}-seed{int(seed)}'
        cmd=[sys.executable,str(HERE/'run_diagnostics.py'),args.case,str(out),
             '--sim-time','50','--depth','5','--seed',seed]
        if project:cmd+=['--project',str(project)]
        subprocess.run(cmd,check=True)
