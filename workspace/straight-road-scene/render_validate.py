import os,json,math
from pathlib import Path
import xml.etree.ElementTree as E
os.environ.setdefault('CUDA_VISIBLE_DEVICES','-1')
os.environ.setdefault('DRJIT_LIBLLVM_PATH','/lib/x86_64-linux-gnu/libLLVM-14.so.1')
import drjit as dr
import matplotlib
matplotlib.use('Agg')
import matplotlib.pyplot as plt
from matplotlib.patches import Rectangle
from sionna.rt import load_scene,Camera,PlanarArray,Transmitter,Receiver,PathSolver
HERE=Path(__file__).resolve().parent
out=HERE/'figures';out.mkdir(exist_ok=True)
layout=json.loads((HERE/'scene/layout.json').read_text())
steps=E.parse(HERE/'mobility.xml').getroot().findall('timestep')
sample=min((s for s in steps if s.find('vehicle') is not None),key=lambda s:abs(float(s.get('time'))-10))
v=sample.find('vehicle');x,y,angle=(float(v.get(k)) for k in ['x','y','angle'])
a=math.radians(angle);cx,cy=x-2.5*math.sin(a),y-2.5*math.cos(a)
net=E.parse(HERE/'scene/sumo/map.net.xml').getroot()
fig,(ax,ax2)=plt.subplots(2,1,figsize=(15,6),gridspec_kw={'height_ratios':[3,1]})
for edge in net.findall('edge'):
 if edge.get('function')=='internal':continue
 for lane in edge.findall('lane'):
  points=[list(map(float,p.split(','))) for p in lane.get('shape').split()]
  xs,ys=zip(*points);w=float(lane.get('width','3.5'))
  ax.fill_between(xs,[t-w/2 for t in ys],[t+w/2 for t in ys],color='#515f6d')
ax.plot([-30,90],[0,0],'--',color='white',lw=1.5)
for d in layout['devices']:
 c='#1671c8' if d['radio']=='wifi' else '#ed8b25'
 ax.scatter(d['x'],d['y'],s=75,color=c,zorder=5)
 label=d['id'].upper();yy=12 if d['radio']=='pc5' else 8
 ax.annotate(label,(d['x'],d['y']),xytext=(d['x'],yy),ha='center',fontsize=10,color=c,arrowprops={'arrowstyle':'-','color':c})
ax.add_patch(Rectangle((cx-2.5,cy-.9),5,1.8,color='#38bdf8',zorder=6))
ax.annotate('veh1  /  WiFi + PC5',(cx,cy),xytext=(cx,-10),ha='center',arrowprops={'arrowstyle':'->'})
ax.annotate('',(70,-7),(45,-7),arrowprops={'arrowstyle':'->','lw':2})
ax.text(57,-11,'Travel direction: east',ha='center')
ax.set(xlim=(-32,92),ylim=(-15,17),xlabel='World x (m)',ylabel='World y (m)',title=f'SUMO network + recorded vehicle pose | t = {sample.get("time")} s')
ax.set_aspect('equal');ax.grid(alpha=.15)
ts=[];xx=[]
for s in steps:
 vv=s.find('vehicle')
 if vv is not None:ts.append(float(s.get('time')));xx.append(float(vv.get('x'))-2.5)
ax2.plot(ts,xx,color='#1671c8');ax2.scatter([float(sample.get('time'))],[cx],color='#ed8b25')
ax2.set(xlabel='Simulation time (s)',ylabel='Car centre x (m)',title='Actual SUMO trajectory: one vehicle, 5 m/s');ax2.grid(alpha=.2)
fig.tight_layout();fig.savefig(out/'sumo-layout.png',dpi=150);fig.savefig(out/'sumo-layout.svg');plt.close(fig)
dr.set_thread_count(4)
scene=load_scene(str(HERE/'scene/sionna/scene.xml'),merge_shapes_exclude_regex='.*')
body=scene.get('car_body');body.position=[cx,cy,.75];body.orientation=[math.radians(90-angle),0,0]
assert abs(float(body.position[0][0])-cx)<1e-4
assert cy-.9>=-3.5 and cy+.9<=0
scene.tx_array=PlanarArray(num_rows=1,num_cols=1,vertical_spacing=.5,horizontal_spacing=.5,pattern='iso',polarization='V')
scene.rx_array=PlanarArray(num_rows=1,num_cols=1,vertical_spacing=.5,horizontal_spacing=.5,pattern='iso',polarization='V')
for d in layout['devices']:scene.add(Transmitter(d['id'],position=d['antenna_position']))
scene.add(Receiver('veh1-wifi',position=[cx+.7,cy,1.8]))
scene.add(Receiver('veh1-pc5',position=[cx-.7,cy,1.8]))
scene.frequency=5.29e9
scene.render_to_file(camera=Camera(position=[30,-120,95],look_at=[30,0,0]),filename=str(out/'sionna-scene.png'),resolution=(1600,800),num_samples=32)
# Verify an RT solve for WiFi independently; no PC5 gain is claimed from this solve.
for d in layout['devices']:
 if d['radio']=='pc5':scene.remove(d['id'])
scene.remove('veh1-pc5')
paths=PathSolver()(scene,max_depth=2,samples_per_src=10000,los=True,specular_reflection=True,seed=42)
valid=str(dr.shape(paths.valid))
report=dict(snapshot_time_s=float(sample.get('time')),sumo_front=[x,y],sionna_body_centre=[cx,cy,.75],body_floor_z=0,body_roof_z=1.5,wifi_endpoint=[cx+.7,cy,1.8],pc5_endpoint=[cx-.7,cy,1.8],fixed_nodes=len(layout['devices']),vehicle_count=1,all_snapshots_have_at_most_one_vehicle=all(len(s.findall('vehicle'))<=1 for s in steps),wifi_rt_solve='completed',path_tensor_shape=valid,scope='SUMO trajectory and Sionna geometry/RT smoke check only; no ns-3 business execution')
(HERE/'validation.json').write_text(json.dumps(report,indent=2));print(json.dumps(report,indent=2))
