#!/usr/bin/env python3
"""Run the compiled packet experiment without changing input tables or old examples."""
import argparse,hashlib,json,subprocess,time,os
from pathlib import Path
HERE=Path(__file__).resolve().parent
def sha(p):return hashlib.sha256(Path(p).read_bytes()).hexdigest()
def main():
 p=argparse.ArgumentParser(description=__doc__);p.add_argument('--input',type=Path,required=True);p.add_argument('--output',type=Path,required=True);p.add_argument('--run',type=int,default=1);p.add_argument('--app-stop',type=float,default=22.5);p.add_argument('--sim-stop',type=float,default=24);p.add_argument('--diagnostic-drop-seq',type=int,default=-1);p.add_argument('--extra-loss-db',type=float,default=0);p.add_argument('--window',type=int,default=2);p.add_argument('--queue',type=int,default=1024);p.add_argument('--fec',type=int,choices=(0,1),default=1);p.add_argument('--frames',type=int,default=2560);p.add_argument('--fixed-wifi1',action='store_true');a=p.parse_args()
 build=json.loads((HERE/'build-report.json').read_text());assert all(sha(HERE/f)==h for f,h in build['source_sha256'].items()),'Sources changed; build first';assert sha(build['binary'])==build['binary_sha256']
 assert (a.input/'READY').exists();config=json.loads((a.input/'input-config.json').read_text());assert a.sim_stop<=config['duration_s'];assert not a.output.exists(),'Choose a new output directory'
 assert config.get('wifi_frequency_hz')==5.29e9 and config.get('wifi_bandwidth_hz')==80e6, 'Regenerate Sionna inputs for 5290 MHz / 80 MHz; old channel tables are incompatible'
 assert sha(a.input/'mobility.csv')==config['mobility_sha256'] and sha(a.input/'channels.csv')==config['channels_sha256']
 a.output.parent.mkdir(parents=True,exist_ok=True)
 cmd=[build['binary'],f'--input={a.input.resolve()}',f'--output={a.output.resolve()}',f'--run={a.run}',f'--appStop={a.app_stop}',f'--simStop={a.sim_stop}',f'--extraLossDb={a.extra_loss_db}',f'--diagnosticDropSeq={a.diagnostic_drop_seq}',f'--windowChunks={a.window}',f'--queueLimit={a.queue}',f'--useFec={a.fec}',f'--totalFrames={a.frames}',f'--fixedWifi1={int(a.fixed_wifi1)}']
 start=time.time();result=subprocess.run(cmd,cwd=HERE/'build',text=True,capture_output=True,env={**os.environ,"LD_LIBRARY_PATH":build.get("runtime_library_path",os.environ.get("LD_LIBRARY_PATH",""))})
 if a.output.exists():
  (a.output/'stdout.log').write_text(result.stdout);(a.output/'stderr.log').write_text(result.stderr)
  metadata={'command':cmd,'returncode':result.returncode,'wall_seconds':time.time()-start,'binary_sha256':build['binary_sha256'],'source_sha256':build['source_sha256'],'input_config':config,'diagnostic_only':a.extra_loss_db!=0 or a.diagnostic_drop_seq>=0}
  (a.output/'run-manifest.json').write_text(json.dumps(metadata,indent=2))
 print(result.stdout,end='');print(result.stderr,end='');raise SystemExit(result.returncode)
if __name__=='__main__':main()
