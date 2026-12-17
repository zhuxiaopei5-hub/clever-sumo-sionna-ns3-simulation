#!/usr/bin/env python3
"""Use the third free container; the original batches reuse these completed/running cases."""
from pathlib import Path
import subprocess
import sys

here = Path(__file__).resolve().parent
for case in ('B', 'C'):
    subprocess.run([sys.executable, str(here / 'run_batch.py'), case,
        str(here / 'runs/main-final-50s'), '--sim-time', '50', '--seeds', '3'], check=True)
