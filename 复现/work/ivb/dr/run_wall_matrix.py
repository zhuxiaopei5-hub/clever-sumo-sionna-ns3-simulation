#!/usr/bin/env python3
from pathlib import Path
import os
import subprocess
import sys

here = Path(__file__).resolve().parent
env = dict(os.environ, IVB_PATHLOSS_AUDIT='1')
for seed in (1, 2, 3):
    for case in ('B', 'C'):
        subprocess.run([sys.executable, str(here / 'run_batch.py'), case,
            str(here / 'runs/blockage-wall'), '--project', str(here / 'blockage-wall-scene'),
            '--sim-time', '30', '--seeds', str(seed)], check=True, env=env)
