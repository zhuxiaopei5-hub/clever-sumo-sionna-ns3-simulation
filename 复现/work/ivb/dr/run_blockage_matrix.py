#!/usr/bin/env python3
from pathlib import Path
import subprocess
import sys

here = Path(__file__).resolve().parent
for case in ('B', 'C'):
    subprocess.run([sys.executable, str(here / 'run_batch.py'), case,
        str(here / 'runs/blockage-final'), '--project', str(here / 'blockage-scene'),
        '--sim-time', '30', '--seeds', '1,2,3'], check=True)
