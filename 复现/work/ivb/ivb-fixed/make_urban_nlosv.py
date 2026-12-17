#!/usr/bin/env python3
"""Create a documented 20-vehicle urban NLOSv variant, preserving original inputs."""
import argparse
import copy
import json
from pathlib import Path
import shutil
import xml.etree.ElementTree as ET

HERE = Path(__file__).resolve().parent


def box(path, length, width, height):
    # Park at z=-10 until SUMO activates the vehicle; body front faces +X.
    vertices = [(x, y, z) for z in (-10-height/2, -10+height/2)
        for x,y in ((-length/2,-width/2),(length/2,-width/2),(length/2,width/2),(-length/2,width/2))]
    quads = [(0,3,2,1),(4,5,6,7)] + [(i,(i+1)%4,(i+1)%4+4,i+4) for i in range(4)]
    faces = [face for a,b,c,d in quads for face in ((a,b,c),(a,c,d))]
    path.write_text('ply\nformat ascii 1.0\nelement vertex 8\nproperty float x\n'
        'property float y\nproperty float z\nelement face 12\n'
        'property list uchar int vertex_indices\nend_header\n' +
        ''.join(' '.join(map(str,v))+'\n' for v in vertices) +
        ''.join('3 '+' '.join(map(str,f))+'\n' for f in faces))


def main():
    p = argparse.ArgumentParser(); p.add_argument('output', type=Path)
    args = p.parse_args(); out=args.output.resolve()
    if out.exists(): raise SystemExit(f'Refusing to overwrite {out}')
    shutil.copytree(HERE/'scene-inputs/original-sumo', out/'sumo')
    shutil.copytree(HERE/'scene-inputs/original-sionna', out/'sionna')
    trucks = {2,8,14,20}  # Fixed design choice: four evenly spaced DSRC IDs, no outcome-based selection.
    route_path = out/'sumo/cars.rou.xml'; routes=ET.parse(route_path); root=routes.getroot()
    types = {v.attrib['id']:v for v in root.findall('vType')}
    for v in types.values(): v.attrib.update(length='5', width='1.8', height='1.5')
    geometry, antennas = {}, {}
    for v in root.findall('vehicle'):
        i=int(v.attrib['id'][3:]); truck=i in trucks
        length,width,height=(7,2.4,3) if truck else (5,1.8,1.5)
        if truck:
            t=copy.deepcopy(types[v.attrib['type']]); t.attrib.update(
                id=f'Truck{i}', length='7',width='2.4',height='3',guiShape='truck')
            root.insert(0,t); v.attrib['type']=t.attrib['id']
            antennas[str(i)]={'height':3.3,'offset':1.8}
        geometry[str(i)]={'length':length,'width':width,'height':height,
            'antenna_height':3.3 if truck else 1.8, 'anchor':'SUMO front centre; body translated backward by half length'}
        box(out/f'sionna/meshes/car_{i}.ply',length,width,height)
    routes.write(route_path,encoding='unicode')
    scene_path=out/'sionna/scene.xml'; tree=ET.parse(scene_path)
    statics=[]
    for shape in tree.getroot().findall('shape'):
        name=shape.attrib.get('id','')
        if 'car_' not in name:
            shape.find('ref').set('id','mat-itu_concrete'); statics.append(name)
    tree.write(scene_path,encoding='unicode')
    (out/'antennas.json').write_text(json.dumps(antennas,indent=2)+'\n')
    (out/'vehicle_geometry.json').write_text(json.dumps(geometry,indent=2)+'\n')
    (out/'simulation.json').write_text(json.dumps({'position_threshold_m':3.0,
        'truck_ids':sorted(trucks),'vehicles':20,'NR':10,'DSRC':10,
        'static_material':'concrete','vehicle_material':'metal',
        'source':'repository Circle scenario; this is not the unpublished exact paper map'},indent=2)+'\n')
    print(json.dumps({'project':str(out),'trucks':sorted(trucks),'static_shapes':statics},indent=2))


if __name__=='__main__': main()
