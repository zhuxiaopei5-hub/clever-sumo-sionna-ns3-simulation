#!/usr/bin/env python3
"""Compare the server's LOS test with a geometric one for a clear and a blocked link.

Usage: test_los.py <project-dir> [depth]
"""
import sys
from pathlib import Path

import numpy as np

from common import mi
from sionna.rt import InteractionType, PathSolver, PlanarArray, Receiver, Transmitter, load_scene

project = Path(sys.argv[1])
depth = int(sys.argv[2]) if len(sys.argv) > 2 else 3
print({k: int(getattr(InteractionType, k)) for k in ("NONE", "SPECULAR", "DIFFUSE", "REFRACTION")})
for label, a, b in (("clear", (0, -1, 1.8), (100, -1, 1.8)), ("blocked", (0, 50, 1.8), (200, 50, 1.8))):
    scene = load_scene(str(project / "sionna/scene.xml"), merge_shapes_exclude_regex="car")
    scene.tx_array = scene.rx_array = PlanarArray(num_rows=1, num_cols=1, pattern="iso", polarization="V")
    scene.add(Transmitter("tx", position=list(a)))
    scene.add(Receiver("rx", position=list(b)))
    paths = PathSolver()(scene=scene, max_depth=depth, max_num_paths_per_src=10000, samples_per_src=10000,
                         los=True, specular_reflection=True, diffuse_reflection=True, refraction=True,
                         synthetic_array=True, seed=42)
    valid = paths.valid.numpy().astype(bool).squeeze()
    types = paths.interactions.numpy().squeeze()[:, valid]
    server_los = bool(np.any(types == 0))
    # A true LOS path has no interaction at all, so even its first slot is NONE.
    true_los = bool(np.any(types[0] == 0))
    a_real, a_imag = paths.a
    power = np.sum(np.abs(a_real.numpy() + 1j * a_imag.numpy()) ** 2)
    print(f"{label}: paths={int(valid.sum())} server_los={server_los} true_los={true_los} "
          f"pathloss={-10 * np.log10(power):.1f} dB\ninteraction slots per path (first 6):\n{types[:, :6]}")
