#!/usr/bin/env python3
"""Deterministic, dependency-free construction of the isolated crossroad scene.

Run netconvert separately using the command written to BUILD.md. Never overwrites
an existing output directory. All coordinates are metres, x east/y north/z up.
"""
import argparse
import hashlib
import json
import math
from pathlib import Path
import xml.etree.ElementTree as ET


def write_json(path, value):
    path.write_text(json.dumps(value, ensure_ascii=False, indent=2) + "\n")


def xml(path, root):
    ET.indent(root)
    ET.ElementTree(root).write(path, encoding="utf-8", xml_declaration=True)


def ply(path, vertices, faces):
    path.write_text("ply\nformat ascii 1.0\n" + f"element vertex {len(vertices)}\n" +
                    "property float x\nproperty float y\nproperty float z\n" +
                    f"element face {len(faces)}\nproperty list uchar int vertex_indices\nend_header\n" +
                    "".join(" ".join(f"{v:.9g}" for v in row) + "\n" for row in vertices) +
                    "".join(str(len(row)) + " " + " ".join(map(str, row)) + "\n" for row in faces))


def box(cx, cy, cz, lx, ly, lz):
    v = [(cx+x*lx/2, cy+y*ly/2, cz+z*lz/2)
         for z in (-1, 1) for x, y in ((-1,-1),(1,-1),(1,1),(-1,1))]
    q = [(0,3,2,1),(4,5,6,7)] + [(i,(i+1)%4,(i+1)%4+4,i+4) for i in range(4)]
    return v, [t for a,b,c,d in q for t in ((a,b,c),(a,c,d))]


def cylinder(x, y, bottom, top, radius, count=12):
    v = [(x+radius*math.cos(2*math.pi*i/count), y+radius*math.sin(2*math.pi*i/count), z)
         for z in (bottom, top) for i in range(count)]
    v += [(x,y,bottom), (x,y,top)]
    f = []
    for i in range(count):
        j=(i+1)%count
        f.extend([(i,j,j+count),(i,j+count,i+count),(2*count,j,i),(2*count+1,i+count,j+count)])
    return v, f


def build(output, proposal=None, duration=120):
    output = output.resolve()
    if output.exists():
        raise SystemExit(f"Refusing to overwrite existing output: {output}")
    output.mkdir(parents=True)
    (output/"sumo").mkdir()
    (output/"sionna"/"meshes").mkdir(parents=True)
    notes = {
        "purpose": "Buildable simple intersection; no original reproduction inputs are modified",
        "units": "m", "axes": {"x":"east","y":"north","z":"up"},
        "bounds": [-60,60,-60,60], "road_width": 7, "lane_width": 3.5,
        "sidewalk_width": 2.5, "sidewalk_top_z": 0.15,
        "traffic": "right-hand; east-west priority; staggered departures; endpoint U-turns",
        "horizon_seconds": duration,
        "radio_status": "Physical device geometry and reference positions only; radio protocol/frequency not selected",
        "geometry_scope": "Flat roads, sidewalks, curbs, two utility poles, two radios, two edge boxes, four moving car meshes; no buildings/trees",
    }
    if proposal:
        data = proposal.read_bytes()
        notes["proposal"] = {"name":proposal.name, "sha256":hashlib.sha256(data).hexdigest()}
        write_json(output/"layout-proposal-source.json",json.loads(data))

    # SUMO keeps world coordinates: netconvert --offset.disable-normalization true.
    nodes=ET.Element("nodes")
    for ident,x,y in (("W",-55,0),("E",55,0),("N",0,55),("S",0,-55),("C",0,0)):
        ET.SubElement(nodes,"node",id=ident,x=str(x),y=str(y),type="priority",radius="4")
    xml(output/"sumo/nodes.nod.xml",nodes)
    edges=ET.Element("edges")
    for arm in "WENS":
        for suffix,start,end in (("in",arm,"C"),("out","C",arm)):
            ET.SubElement(edges,"edge",id=f"{arm}_{suffix}",attrib={"from":start,"to":end},
                          priority="2" if arm in "WE" else "1",numLanes="1",width="3.5",speed="8.33")
    xml(output/"sumo/edges.edg.xml",edges)
    connections=ET.Element("connections")
    for start,end in (("W","E"),("E","W"),("S","N"),("N","S")):
        ET.SubElement(connections,"connection",attrib={"from":f"{start}_in","to":f"{end}_out"},fromLane="0",toLane="0")
    for arm in "WENS":
        ET.SubElement(connections,"connection",attrib={"from":f"{arm}_out","to":f"{arm}_in"},fromLane="0",toLane="0")
    xml(output/"sumo/connections.con.xml",connections)
    routes=ET.Element("routes")
    ET.SubElement(routes,"vType",id="passenger",vClass="passenger",length="5",width="1.8",height="1.5",
                  minGap="2.5",accel="2.6",decel="4.5",emergencyDecel="9",maxSpeed="8.33",sigma="0",tau="1")
    # Long explicit valid paths preserve exactly four vehicle identities throughout the run.
    # Starting departPos=20 gives nominal front x/y=+-35 m, apart from SUMO lane-end geometry.
    for i,(start,end,depart) in enumerate((("W","E",0),("E","W",0.6),("S","N",2),("N","S",2.6)),1):
        circuit=[f"{start}_in",f"{end}_out",f"{end}_in",f"{start}_out"]
        sequence=circuit*max(20, math.ceil(duration/20))
        ET.SubElement(routes,"route",id=f"route_{i}",edges=" ".join(sequence))
    for i,depart in enumerate((0,0.6,2,2.6),1):
        ET.SubElement(routes,"vehicle",id=f"veh{i}",type="passenger",route=f"route_{i}",
                      depart=str(depart),departLane="0",departPos="20",departSpeed="4")
    xml(output/"sumo/cars.rou.xml",routes)
    config=ET.Element("configuration")
    inp=ET.SubElement(config,"input")
    ET.SubElement(inp,"net-file",value="map.net.xml")
    ET.SubElement(inp,"route-files",value="cars.rou.xml")
    timing=ET.SubElement(config,"time")
    for k,v in (("begin","0"),("end",str(duration)),("step-length","0.1")):
        ET.SubElement(timing,k,value=v)
    processing=ET.SubElement(config,"processing")
    for k,v in (("time-to-teleport","-1"),("collision.action","warn"),("collision.check-junctions","true")):
        ET.SubElement(processing,k,value=v)
    xml(output/"sumo/map.sumo.cfg",config)

    scene=ET.Element("scene",version="2.1.0")
    ET.SubElement(ET.SubElement(scene,"integrator",type="path"),"integer",name="max_depth",value="8")
    for material,color in (("itu_concrete","0.62 0.64 0.60"),("itu_metal","0.40 0.45 0.51")):
        material_node=ET.SubElement(scene,"bsdf",type="diffuse",id="mat-"+material)
        ET.SubElement(material_node,"rgb",name="reflectance",value=color)
    emitter=ET.SubElement(scene,"emitter",type="constant")
    ET.SubElement(emitter,"rgb",name="radiance",value="0.85 0.85 0.85")
    objects=[]
    def shape(name,mesh,material,kind,extra=None):
        vertices,faces=mesh
        filename=f"meshes/{name}.ply"
        ply(output/"sionna"/filename,vertices,faces)
        sh=ET.SubElement(scene,"shape",type="ply",id="mesh-"+name,name="mesh-"+name)
        ET.SubElement(sh,"string",name="filename",value=filename)
        ET.SubElement(sh,"boolean",name="face_normals",value="true")
        ET.SubElement(sh,"ref",id="mat-"+material,name="bsdf")
        bound=[[min(v[k] for v in vertices),max(v[k] for v in vertices)] for k in range(3)]
        objects.append({"id":name,"kind":kind,"radio_material":material,"aabb":bound,
                        "vertices":len(vertices),"triangles":len(faces),**(extra or {})})
    # Flat ground under roads, avoiding coplanar duplicate road surfaces at centre.
    shape("ground",box(0,0,-0.10,120,120,0.10),"itu_concrete","ground")
    shape("road_ns",box(0,0,-0.025,7,120,0.05),"itu_concrete","road")
    for side in (-1,1):
        shape(f"road_ew_{side:+d}",box(side*31.75,0,-0.025,56.5,7,0.05),"itu_concrete","road")
    for sx in (-1,1):
        for sy in (-1,1):
            # L-shaped sidewalks and curb strips partition each quadrant without solid overlap.
            shape(f"sidewalk_h_{sx}_{sy}",box(sx*31.82,sy*4.82,0.05,56.36,2.36,0.20),"itu_concrete","sidewalk")
            shape(f"sidewalk_v_{sx}_{sy}",box(sx*4.82,sy*33,0.05,2.36,54,0.20),"itu_concrete","sidewalk")
            shape(f"curb_h_{sx}_{sy}",box(sx*31.75,sy*3.57,0.05,56.5,0.14,0.20),"itu_concrete","curb")
            shape(f"curb_v_{sx}_{sy}",box(sx*3.57,sy*31.82,0.05,0.14,56.36,0.20),"itu_concrete","curb")
    devices=[]
    for kind,x,y,dx,color in (("v2x",-5,5,0.35,"#1677d2"),("wifi",5,-5,-0.35,"#e87722")):
        shape(f"pole_{kind}",cylinder(x,y,0,6,0.08),"itu_metal","utility_pole")
        ax=x+dx
        shape(f"radio_{kind}",box(ax,y,4.35,0.24,0.40,0.50),"itu_metal","radio_enclosure")
        shape(f"edge_compute_{kind}",box(ax,y,3.30,0.32,0.45,0.50),"itu_metal","edge_compute_enclosure")
        shape(f"antenna_{kind}",cylinder(ax,y,4.60,4.90,0.015),"itu_metal","radio_antenna_visual")
        shape(f"bracket_{kind}",box(x+dx/2,y,4.25,abs(dx),0.04,0.04),"itu_metal","mounting_bracket")
        devices.append({"id":"edge_"+kind,"role":"V2X RSU + edge computing" if kind=="v2x" else "Wi-Fi AP + edge computing",
                        "stationary":True,"pole_base":[x,y,0],"pole_top_z":6,
                        "antenna_reference":[ax,y,5],"antenna_mesh_top_z":4.9,
                        "antenna_phase_centre_clearance_m":0.1,
                        "offset_from_pole_axis":[dx,0,5],"radio_standard":None,"carrier_frequency_hz":None,
                        "simulation_node_status":"geometry_only_pending_network_device_integration","color":color})
    vehicle_geometry={}
    for i in range(1,5):
        shape(f"car_{i}",box(0,0,-10,5,1.8,1.5),"itu_metal","dynamic_vehicle",
              {"sumo_id":f"veh{i}","initial_state":"hidden below ground until first position update"})
        vehicle_geometry[str(i)]={"length":5,"width":1.8,"height":1.5,"antenna_height":1.8,
                                   "anchor":"SUMO front centre; body shifted back by 2.5 m along heading",
                                   "initial_mesh_centre_z":-10}
    xml(output/"sionna/scene.xml",scene)
    write_json(output/"geometry-manifest.json",{"objects":objects,"layout":notes})
    write_json(output/"edge_devices.json",{"devices":devices,"scope":"Physical models and fixed coordinates; not yet active ns-3 radio/compute nodes"})
    write_json(output/"vehicle_geometry.json",vehicle_geometry)
    write_json(output/"antennas.json",{str(i):{"height":1.8,"offset":1.05} for i in range(1,5)})
    write_json(output/"simulation.json",{"vehicles":4,"NR":2,"DSRC":2,"position_threshold_m":0.5,
                                         "site":"crossroad120","fixed_edge_devices":2,"configured_duration_s":duration,
                                         "radio_assignment_note":"NR/DSRC counts preserve existing driver defaults; custom RSU/AP radios remain unconfigured"})
    build_doc="""# Isolated crossroad scene

Coordinates: metres, east +X, north +Y, up +Z. Site is 120 x 120 m; roads are 7 m wide (one 3.5 m lane per direction); sidewalks are 2.5 m wide with top z=0.15 m.

Compile SUMO without coordinate normalisation:

```bash
/home/sim/venvs/sumo118/bin/netconvert --node-files sumo/nodes.nod.xml --edge-files sumo/edges.edg.xml --connection-files sumo/connections.con.xml --output-file sumo/map.net.xml --offset.disable-normalization true --no-turnarounds false --junctions.corner-detail 5
/home/sim/venvs/sumo118/bin/sumo -c sumo/map.sumo.cfg --seed 1 --fcd-output mobility.xml --tripinfo-output tripinfo.xml --collision-output collisions.xml --summary-output summary.xml
```

The west/east road has priority. Four vehicles depart at 0, 0.6, 2, and 2.6 s; safe SUMO car-following and right-of-way remain enabled. Routes repeatedly travel across the junction and U-turn at the ends of the four arms (SUMO endpoints at ±55 m, leaving 5 m of the 120 m site for U-turn clearance). Endpoint U-turns are an explicit closed-test-site simplification, not a real public-road map. The exact four vehicle IDs are kept for the full run.

Physical pole, RSU/AP, edge-box and antenna geometry is present. Their protocols, frequencies, network devices, V2I application and edge workload are not yet configured. An enclosure alone does not create a communicating ns-3 station. The reference position is 0.35 m to the side of each pole axis and 0.10 m above the visible antenna tip to avoid launching a ray inside metal. No radio performance has been claimed by scene construction.

SUMO x/y is the vehicle front centre. The dynamic Sionna update must translate the body backwards by half its length using the SUMO heading while keeping the radio reference at z=1.8 m. Hidden vehicle meshes start centred at z=-10 m until activated. For this simple four-car scene the driver should pass vehicle geometry/antenna settings and use the generated input paths, not original Circle inputs.

`layout.svg` is a scaled overhead plan with the illustrative pre-motion car positions. `geometry-manifest.json` records every solid object's bounds and material. Roads and sidewalks both use ITU concrete as a documented first-pass radio approximation; the dark asphalt in the overhead SVG is visual only. Metal is used for poles, equipment enclosures and simplified car bodies. No material is calibrated to field measurements.
"""
    (output/"BUILD.md").write_text(build_doc)
    write_svg(output/"layout.svg",devices)
    files={str(p.relative_to(output)):hashlib.sha256(p.read_bytes()).hexdigest() for p in sorted(output.rglob("*")) if p.is_file()}
    write_json(output/"input-sha256.json",files)
    print(json.dumps({"output":str(output),"objects":len(objects),"vehicles":4,"fixed_devices":2},indent=2))


def write_svg(path, devices):
    # No inferred geometry: 6 px equals one metre. The drawing follows actual mesh bounds.
    def xy(x,y): return 500+x*6,440-y*6
    parts=['<svg xmlns="http://www.w3.org/2000/svg" width="1000" height="960" viewBox="0 0 1000 960">',
           '<defs><marker id="arrow" viewBox="0 0 10 10" refX="8" refY="5" markerWidth="6" markerHeight="6" orient="auto-start-reverse"><path d="M0 0L10 5L0 10z" fill="#253446"/></marker></defs>',
           '<rect width="1000" height="960" fill="#fff"/>',
           '<g font-family="Noto Sans CJK SC, sans-serif" fill="#253446">',
           '<text x="500" y="32" font-size="24" text-anchor="middle">十字路口场景：可构建的整体平面布局</text>',
           '<text x="500" y="58" font-size="15" text-anchor="middle">120 × 120 m · 右侧通行 · 四辆移动车辆 · 两处杆载边缘设备</text>']
    def rect(x,y,w,h,fill,stroke=None,extra=""):
        xx,yy=xy(x,y+h)
        parts.append(f'<rect x="{xx}" y="{yy}" width="{w*6}" height="{h*6}" fill="{fill}" '+
                     (f'stroke="{stroke}" ' if stroke else '')+extra+'/>')
    rect(-60,-60,120,120,"#dfe6d5","#889781")
    rect(-60,-6,120,12,"#bbc0c5")
    rect(-6,-60,12,120,"#bbc0c5")
    rect(-60,-3.5,120,7,"#48515a")
    rect(-3.5,-60,7,120,"#48515a")
    for a,b,c,d in ((-60,0,-6,0),(6,0,60,0),(0,-60,0,-6),(0,6,0,60)):
        x1,y1=xy(a,b);x2,y2=xy(c,d)
        parts.append(f'<line x1="{x1}" y1="{y1}" x2="{x2}" y2="{y2}" stroke="#f5d56b" stroke-width="2" stroke-dasharray="10 8"/>')
    initial=[(-37.5,-1.75,5,1.8,1,0),(37.5,1.75,5,1.8,-1,0),(1.75,-37.5,1.8,5,0,1),(-1.75,37.5,1.8,5,0,-1)]
    for i,(x,y,w,h,dx,dy) in enumerate(initial,1):
        rect(x-w/2,y-h/2,w,h,"#438ec8","#163954")
        x1,y1=xy(x+dx*4,y+dy*4);x2,y2=xy(x+dx*10,y+dy*10)
        parts.append(f'<line x1="{x1}" y1="{y1}" x2="{x2}" y2="{y2}" stroke="#253446" stroke-width="2.5" marker-end="url(#arrow)"/>')
        tx,ty=xy(x+(-3 if dy else 0),y+(5 if dx else 0))
        parts.append(f'<text x="{tx}" y="{ty}" font-size="14" text-anchor="middle">veh{i}</text>')
    for dev in devices:
        x,y,_=dev["pole_base"];px,py=xy(x,y); left=x<0
        lx=230 if left else 770;ly=py-80 if left else py+95;anchor="end" if left else "start"
        parts.append(f'<circle cx="{px}" cy="{py}" r="4" fill="{dev["color"]}"/>')
        parts.append(f'<path d="M{px},{py} L{lx+(8 if left else -8)},{ly}" stroke="{dev["color"]}" stroke-width="1.5" fill="none"/>')
        label="V2X RSU + 边缘计算" if left else "Wi-Fi AP + 边缘计算"
        parts.append(f'<text x="{lx}" y="{ly-8}" font-size="17" font-weight="bold" text-anchor="{anchor}" fill="{dev["color"]}">{label}</text>')
        parts.append(f'<text x="{lx}" y="{ly+14}" font-size="13" text-anchor="{anchor}">杆位 ({x}, {y}) m · 杆顶 6 m</text>')
        parts.append(f'<text x="{lx}" y="{ly+33}" font-size="13" text-anchor="{anchor}">天线参考高 5 m · 固定节点</text>')
    parts.extend(['<line x1="140" y1="837" x2="860" y2="837" stroke="#253446" marker-start="url(#arrow)" marker-end="url(#arrow)"/>',
                  '<text x="500" y="862" font-size="16" text-anchor="middle">120 m</text>',
                  '<line x1="900" y1="800" x2="900" y2="80" stroke="#253446" marker-start="url(#arrow)" marker-end="url(#arrow)"/>',
                  '<text x="927" y="440" font-size="16" transform="rotate(90 927 440)">120 m</text>',
                  '<path d="M80,170V105" stroke="#253446" stroke-width="3" marker-end="url(#arrow)"/>',
                  '<text x="80" y="94" font-size="18" text-anchor="middle">N / 北</text>',
                  '<text x="500" y="893" font-size="15" text-anchor="middle">道路 7 m（2 × 3.5 m） · 人行道 2.5 m · 路口中心 O(0,0)</text>',
                  '<text x="500" y="920" font-size="13" text-anchor="middle">车辆绘于示意初始位置；仿真采用错开发车、东西主路优先及道路端部掉头往返。</text>',
                  '<text x="500" y="942" font-size="13" text-anchor="middle">设备几何已定义；无线制式、频率和边缘计算业务尚待配置。</text>', '</g></svg>'])
    path.write_text("\n".join(parts)+"\n")


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--output",required=True,type=Path)
    p.add_argument("--proposal",type=Path)
    p.add_argument("--duration",type=int,default=120)
    a=p.parse_args()
    if a.duration < 10: p.error("duration must be at least 10 seconds")
    build(a.output,a.proposal,a.duration)


if __name__=="__main__":main()
