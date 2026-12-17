#!/usr/bin/env python3
"""Create a tiny project (one building inside a ring road) used to test the tools end to end.

Usage: make_demo.py <project-dir>   Then run make_scene.py, check_scene.py and run_custom.sh.
"""
import re
import subprocess
import sys
from pathlib import Path

project = Path(sys.argv[1])
LOCATION = ('<location netOffset="-394175.96,-4989734.74" convBoundary="0,0,200,100" '
            'origBoundary="7.65,45.05,7.68,45.08" '
            'projParameter="+proj=utm +zone=32 +ellps=WGS84 +datum=WGS84 +units=m +no_defs"/>')
static, sumo = project / "static", project / "sumo"
static.mkdir(parents=True, exist_ok=True)
sumo.mkdir(parents=True, exist_ok=True)


def write_ply(path, vertices, faces):
    header = (f"ply\nformat ascii 1.0\nelement vertex {len(vertices)}\nproperty float x\nproperty float y\n"
              f"property float z\nelement face {len(faces)}\nproperty list uchar int vertex_indices\nend_header\n")
    body = "".join(" ".join(map(str, v)) + "\n" for v in vertices)
    body += "".join(f"{len(f)} " + " ".join(map(str, f)) + "\n" for f in faces)
    path.write_text(header + body)


write_ply(static / "Ground-itu_concrete.ply", [(-40, -40, 0), (240, -40, 0), (240, 140, 0), (-40, 140, 0)],
          [(0, 1, 2), (0, 2, 3)])
x0, x1, y0, y1, h = 40, 160, 25, 75, 20
corners = [(x, y, z) for z in (0, h) for x, y in ((x0, y0), (x1, y0), (x1, y1), (x0, y1))]
sides = [(i, (i + 1) % 4, (i + 1) % 4 + 4, i + 4) for i in range(4)] + [(4, 5, 6, 7)]
write_ply(static / "Building-itu_brick.ply", corners,
          [t for a, b, c, d in sides for t in ((a, b, c), (a, c, d))])

(sumo / "demo.nod.xml").write_text("""<nodes>
  <node id="sw" x="0" y="0" type="priority"/><node id="se" x="200" y="0" type="priority"/>
  <node id="ne" x="200" y="100" type="priority"/><node id="nw" x="0" y="100" type="priority"/>
</nodes>
""")
(sumo / "demo.edg.xml").write_text("""<edges>
  <edge id="s" from="sw" to="se" numLanes="1" speed="14"/><edge id="e" from="se" to="ne" numLanes="1" speed="14"/>
  <edge id="n" from="ne" to="nw" numLanes="1" speed="14"/><edge id="w" from="nw" to="sw" numLanes="1" speed="14"/>
</edges>
""")
subprocess.run(["netconvert", "--node-files", str(sumo / "demo.nod.xml"), "--edge-files", str(sumo / "demo.edg.xml"),
                "--offset.disable-normalization", "true", "--no-turnarounds", "true",
                "-o", str(sumo / "map.net.xml")], check=True)
# Without a projection SUMO returns x,y as lon,lat, so distances are wrong and PRR comes out 0.
net = sumo / "map.net.xml"
net.write_text(re.sub(r'<location [^>]*/>', LOCATION, net.read_text()))
departs = "\n".join(f'  <vehicle id="veh{i}" type="Car" depart="{(i - 1) * 10}" route="ring"/>' for i in range(1, 5))
(sumo / "cars.rou.xml").write_text(f"""<routes>
  <vType id="Car" accel="3" decel="6" length="4.4" width="1.8" height="1.5" maxSpeed="14"/>
  <route id="ring" edges="s e n w" repeat="50"/>
{departs}
</routes>
""")
(sumo / "map.sumo.cfg").write_text("""<configuration>
  <input><net-file value="map.net.xml"/><route-files value="cars.rou.xml"/></input>
  <time><begin value="0"/><end value="600"/><step-length value="0.1"/></time>
</configuration>
""")
print(f"demo project in {project}")
