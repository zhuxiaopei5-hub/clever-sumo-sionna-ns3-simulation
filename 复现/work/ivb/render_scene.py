#!/usr/bin/env python3
"""Render a Sionna scene from above and at an angle, to look at the buildings used for ray tracing.

Usage (inside a van3twin-ivb container): render_scene.py <scene.xml> <out-prefix> [samples]
Writes <out-prefix>-top.png and <out-prefix>-oblique.png, and lists the scene's objects.
"""
import collections
import re
import sys

from sionna.rt import Camera, load_scene

scene_file, prefix = sys.argv[1], sys.argv[2]
samples = int(sys.argv[3]) if len(sys.argv) > 3 else 32

scene = load_scene(scene_file, merge_shapes_exclude_regex="car")
names = collections.Counter(re.sub(r"[-_]?\d+$", "", name) for name in scene.objects)
print("objects:", dict(names))
box = scene.mi_scene.bbox()
low, high = [float(v) for v in box.min], [float(v) for v in box.max]
print(f"bounds: x {low[0]:.1f}..{high[0]:.1f}  y {low[1]:.1f}..{high[1]:.1f}  z {low[2]:.1f}..{high[2]:.1f}")

centre = [(low[i] + high[i]) / 2 for i in range(3)]
span = max(high[0] - low[0], high[1] - low[1])
views = {
    "top": ([centre[0], centre[1] + 0.01, centre[2] + span * 1.1], centre),
    "oblique": ([centre[0] - span * 0.45, centre[1] - span * 0.65, centre[2] + span * 0.45], centre),
}
for view, (position, look_at) in views.items():
    scene.render_to_file(camera=Camera(position=position, look_at=look_at), filename=f"{prefix}-{view}.png",
                         resolution=(1400, 900), num_samples=samples)
    print("wrote", f"{prefix}-{view}.png")
