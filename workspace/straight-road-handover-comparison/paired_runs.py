from pathlib import Path
import subprocess
import sys
import argparse
from concurrent.futures import ThreadPoolExecutor
here=Path(__file__).resolve().parent
parser=argparse.ArgumentParser(description='Run five paired dynamic/fixed WiFi experiments')
parser.add_argument('--output-root',type=Path,default=here/'results')
options=parser.parse_args()
def run_one(task):
    run, policy=task
    cmd=[sys.executable,str(here/'run.py'),'--input',str(here.parent/'straight-road-reception/inputs/straight-24s'),'--output',str(options.output_root/f'run-{run}'/policy),'--run',str(run),'--frames','65536']
    if policy=='fixed':
        cmd.append('--fixed-wifi1')
    subprocess.run(cmd,check=True)
if __name__=='__main__':
    with ThreadPoolExecutor(max_workers=2) as pool:
        list(pool.map(run_one,((i,p) for i in range(1,6) for p in ('dynamic','fixed'))))
