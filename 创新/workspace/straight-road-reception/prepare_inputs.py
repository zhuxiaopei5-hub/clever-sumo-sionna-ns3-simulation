"""SUMO FCD -> aligned dynamic Sionna RT for independent WiFi and PC5 bands."""
import os,json,csv,math,hashlib,argparse
from pathlib import Path
import xml.etree.ElementTree as E
os.environ.setdefault('CUDA_VISIBLE_DEVICES','-1')
os.environ.setdefault('DRJIT_LIBLLVM_PATH','/lib/x86_64-linux-gnu/libLLVM-14.so.1')
import numpy as np
import drjit as dr
from sionna.rt import load_scene,PlanarArray,Transmitter,Receiver,PathSolver
HERE=Path(__file__).resolve().parent;SOURCE=HERE.parent/'straight-road-scene'
def sha(p):return hashlib.sha256(p.read_bytes()).hexdigest()
ap=argparse.ArgumentParser();ap.add_argument('--output',type=Path,required=True);ap.add_argument('--samples',type=int,default=10000);ap.add_argument('--scene-root',type=Path,default=SOURCE);a=ap.parse_args()
SOURCE=a.scene_root.resolve()
a.output.mkdir(parents=True,exist_ok=False);dr.set_thread_count(4)
layout=json.loads((SOURCE/'scene/layout.json').read_text());fixed={1:layout['devices'][-1]['antenna_position'],**{i+2:d['antenna_position'] for i,d in enumerate(layout['devices'][:5])}}
states={round(float(s.get('time')),1):s.find('vehicle') for s in E.parse(SOURCE/'mobility.xml').getroot().findall('timestep')}
scene=load_scene(str(SOURCE/'scene/sionna/scene.xml'),merge_shapes_exclude_regex='.*')
scene.tx_array=PlanarArray(num_rows=1,num_cols=1,vertical_spacing=.5,horizontal_spacing=.5,pattern='iso',polarization='V')
scene.rx_array=PlanarArray(num_rows=1,num_cols=1,vertical_spacing=.5,horizontal_spacing=.5,pattern='iso',polarization='V')
solver=PathSolver();body=scene.get('car_body');max_error=0;rows=0;active_count=0
mf=(a.output/'mobility.csv').open('w');cf=(a.output/'channels.csv').open('w');mw=csv.writer(mf);cw=csv.writer(cf)
mw.writerow(['time_s','node','name','active','x','y','z','speed_mps','angle_deg'])
cw.writerow(['time_s','radio','tx','rx','frequency_hz','bandwidth_hz','gain_db','delay_s','paths','los','blockers','distance_m','incoherent_gain_db'])
ef=(a.output/'endpoints.csv').open('w');ew=csv.writer(ef);ew.writerow(['time_s','radio','node','x','y','z'])
for step in range(241):
 t=round(step*.1,1);v=states.get(t);active=v is not None
 if active:
  x,y,heading,speed=[float(v.get(k)) for k in ('x','y','angle','speed')];angle=math.radians(heading)
  centre=[x-2.5*math.sin(angle),y-2.5*math.cos(angle),.75]
  assert -3.5<=centre[1]-.9 and centre[1]+.9<=0
  assert -30-1e-6<=centre[0]-2.5 and centre[0]+2.5<=90+1e-6
  body.position=centre;body.orientation=[math.radians(90-heading),0,0]
  max_error=max(max_error,max(abs(float(body.position[k][0])-centre[k]) for k in range(3)));active_count+=1
 else:centre=[1000,0,-10];heading=90;speed=0;body.position=centre
 mw.writerow([t,0,'veh1',int(active),centre[0],centre[1],1.8,speed,heading])
 for n,pos in fixed.items():mw.writerow([t,n,'rsu' if n==1 else f'wifi{n-1}',1,*pos,0,0])
 for radio,freq,bw,ids,offset in [(0,5.29e9,80e6,[0,2,3,4,5,6],.7),(1,5.89e9,10e6,[0,1],-.7)]:
  pos={**fixed,0:[centre[0]+offset,centre[1],1.8]}
  for n in ids:
   ew.writerow([t,radio,n,*pos[n]]);scene.add(Transmitter(f'tx{n}',position=pos[n]));scene.add(Receiver(f'rx{n}',position=pos[n]))
  scene.frequency=freq
  paths=solver(scene,max_depth=3,samples_per_src=a.samples,max_num_paths_per_src=10000,los=True,specular_reflection=True,diffuse_reflection=False,refraction=False,synthetic_array=True,seed=42)
  re,im=paths.a;coeff=re.numpy()+1j*im.numpy();valid=paths.valid.numpy();tau=paths.tau.numpy()
  for ai,tx in enumerate(ids):
   for bi,rx in enumerate(ids):
    if tx==rx:continue
    c=coeff[bi,0,ai,0,:];mask=valid[bi,ai,:].astype(bool)&np.isfinite(c)&(np.abs(c)>0)
    if (tx==0 or rx==0) and not active:mask[:]=False
    dist=float(np.linalg.norm(np.array(pos[tx])-pos[rx]));delays=tau[bi,ai,:][mask]
    if mask.any():
     phase=np.exp(-2j*np.pi*(freq+np.linspace(-bw/2,bw/2,65)[:,None])*delays[None,:])
     gain=10*math.log10(max(float(np.mean(np.abs(phase@c[mask])**2)),1e-30));delay=float(delays.min());inc=10*math.log10(max(float(np.sum(abs(c[mask])**2)),1e-30))
    else:gain=-300;delay=dist/299792458;inc=-300
    cw.writerow([t,radio,tx,rx,freq,bw,gain,delay,int(mask.sum()),-1,'not_classified',dist,inc]);rows+=1
  for n in ids:scene.remove(f'tx{n}');scene.remove(f'rx{n}')
 if step%20==0:print(f'RT t={t:.1f}s rows={rows}',flush=True)
mf.close();cf.close();ef.close()
cfg=dict(duration_s=24,step_s=.1,wifi_frequency_hz=5.29e9,wifi_bandwidth_hz=80e6,pc5_frequency_hz=5.89e9,pc5_bandwidth_hz=10e6,pc5_rf_status='inherited assumption; hardware unverified',max_depth=3,samples_per_src=a.samples,seed=42,channel_rows=rows,mobility_sha256=sha(a.output/'mobility.csv'),channels_sha256=sha(a.output/'channels.csv'),source_sha256={str(p):sha(p) for p in [SOURCE/'mobility.xml',SOURCE/'scene/sumo/map.net.xml',SOURCE/'scene/sionna/scene.xml',Path(__file__)]},alignment=dict(active_snapshots=active_count,max_body_coordinate_error_m=max_error,body_in_lane=True,endpoint_offsets_m=[.7,-.7],anchor='SUMO front minus half length',interpolation='zero-order hold'))
(a.output/'input-config.json').write_text(json.dumps(cfg,indent=2));(a.output/'READY').write_text('complete\n');print(json.dumps(cfg['alignment']))
