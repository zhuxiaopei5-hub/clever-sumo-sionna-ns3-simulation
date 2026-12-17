"""Build a separate straight-road scene; reuse only pure mesh helpers."""
import sys,json,subprocess,argparse
from pathlib import Path
import xml.etree.ElementTree as E
HERE=Path(__file__).resolve().parent
sys.path.insert(0,str(HERE.parent/'crossroad'))
from build_scene import box,cylinder,ply,xml

parser=argparse.ArgumentParser(description=__doc__)
parser.add_argument('--output',type=Path,default=HERE/'scene')
out=parser.parse_args().output.resolve()
out.mkdir(parents=True,exist_ok=False)
for d in ['sumo','sionna/meshes']: (out/d).mkdir(parents=True)
nodes=E.Element('nodes')
for name,x in [('W',-30),('E',90)]: E.SubElement(nodes,'node',id=name,x=str(x),y='0',type='dead_end')
xml(out/'sumo/nodes.nod.xml',nodes)
edges=E.Element('edges')
for name,a,b in [('east','W','E'),('west','E','W')]: E.SubElement(edges,'edge',id=name,attrib={'from':a,'to':b},numLanes='1',width='3.5',speed='5',spreadType='right')
xml(out/'sumo/edges.edg.xml',edges)
routes=E.Element('routes')
E.SubElement(routes,'vType',id='car',length='5',width='1.8',height='1.5',maxSpeed='5',sigma='0',speedFactor='1',speedDev='0')
E.SubElement(routes,'route',id='straight',edges='east')
E.SubElement(routes,'vehicle',id='veh1',type='car',route='straight',depart='0',departPos='5',departSpeed='5')
xml(out/'sumo/cars.rou.xml',routes)
cfg=E.Element('configuration'); inp=E.SubElement(cfg,'input')
E.SubElement(inp,'net-file',value='map.net.xml'); E.SubElement(inp,'route-files',value='cars.rou.xml'); E.SubElement(inp,'additional-files',value='devices.add.xml')
tim=E.SubElement(cfg,'time')
for k,v in [('begin','0'),('end','24'),('step-length','0.1')]: E.SubElement(tim,k,value=v)
xml(out/'sumo/map.sumocfg',cfg)
devices=[dict(id=f'wifi{i+1}',x=i*15,y=5,z=5,radio='wifi',frequency_hz=5.29e9,bandwidth_hz=80e6) for i in range(5)]
devices.append(dict(id='pc5-rsu',x=-4,y=5,z=5,radio='pc5',frequency_hz=5.89e9,bandwidth_hz=10e6))
add=E.Element('additional')
for d in devices:E.SubElement(add,'poi',id=d['id'],x=str(d['x']),y=str(d['y']),color='0,100,255' if d['radio']=='wifi' else '255,140,0')
xml(out/'sumo/devices.add.xml',add)
s=E.Element('scene',version='2.1.0')
E.SubElement(E.SubElement(s,'integrator',type='path'),'integer',name='max_depth',value='8')
for mat,col in [('itu_concrete','0.35 0.37 0.39'),('itu_metal','0.45 0.55 0.65')]:
 b=E.SubElement(s,'bsdf',type='diffuse',id='mat-'+mat);E.SubElement(b,'rgb',name='reflectance',value=col)
E.SubElement(E.SubElement(s,'emitter',type='constant'),'rgb',name='radiance',value='1 1 1')
objects=[]
def shape(name,mesh,mat):
 name=name.replace('.', '_');v,f=mesh;ply(out/'sionna/meshes'/f'{name}.ply',v,f)
 sh=E.SubElement(s,'shape',type='ply',id='mesh-'+name,name='mesh-'+name)
 E.SubElement(sh,'string',name='filename',value=f'meshes/{name}.ply');E.SubElement(sh,'ref',id='mat-'+mat,name='bsdf')
 objects.append(name)
shape('ground',box(30,0,-.15,130,25,.2),'itu_concrete')
shape('road',box(30,0,-.025,120,7,.05),'itu_concrete')
for y in [-4.75,4.75]:shape('sidewalk_'+str(y),box(30,y,.075,120,2.5,.15),'itu_concrete')
for d in devices:
 x,y=d['x'],d['y'];n=d['id']
 shape(n+'_pole',cylinder(x,y,.15,5.6,.08),'itu_metal')
 shape(n+'_radio',box(x,y-.35,4.4,.35,.25,.55),'itu_metal')
 shape(n+'_compute',box(x,y-.35,3.3,.4,.3,.5),'itu_metal')
 shape(n+'_antenna',cylinder(x,y-.35,4.7,4.9,.025),'itu_metal')
 d['antenna_position']=[x,y-.35,5]
shape('car_body',box(0,0,0,5,1.8,1.5),'itu_metal')
xml(out/'sionna/scene.xml',s)
(out/'layout.json').write_text(json.dumps(dict(devices=devices,road_bounds=[-30,90,-3.5,3.5],vehicle=dict(length=5,width=1.8,height=1.5,speed_mps=5),objects=objects,pc5_parameters='inherited simulation assumptions; real hardware not verified',status='geometry and mobility only; no network scheduling implemented'),indent=2))
print(out)
