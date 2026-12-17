#!/usr/bin/env python3
"""Run in the plotting container; wait for formal runs and audited pair files."""
from pathlib import Path
import subprocess
import sys
import time

HERE=Path(__file__).resolve().parent
groups=('native-d5','urban-nlosv-d5')
while True:
    runs=[HERE/f'runs/{group}/{case}-seed{seed}' for group in groups
          for case in ('A3','B','C') for seed in (1,2,3)]
    failed=[str(run) for run in runs if (run/'FAILED').exists()]
    if failed:raise RuntimeError(f'Formal run failed: {failed}')
    ready=(all((run/'DONE').exists() for run in runs) and
           all((HERE/f'results/{group}-seed{seed}/ANALYZED').exists() for group in groups for seed in (1,2,3)))
    if ready:break
    time.sleep(30)
for group in groups:
    subprocess.run([sys.executable,str(HERE/'plot_fixed.py'),str(HERE/'runs'/group),
        '--output',str(HERE/f'results/{group}-sinr.png')],check=True)
(HERE/'results/PLOTS_DONE').touch()
print('Formal distribution plots complete',flush=True)
