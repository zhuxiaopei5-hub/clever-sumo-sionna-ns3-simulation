#!/usr/bin/env python3
from pathlib import Path
import subprocess
import sys

here = Path(__file__).resolve().parent
for seed in (1, 2, 3):
    for case in ('B', 'C'):
        subprocess.run([sys.executable, str(here / 'run_batch.py'), case,
            str(here / 'runs/blockage-wide-350'), '--project', str(here / 'blockage-scene'),
            '--sim-time', '30', '--seeds', str(seed), '--binary', str(here / 'ns3-ivb-wide-capture-350')], check=True)
