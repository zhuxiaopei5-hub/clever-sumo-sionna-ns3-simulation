#!/usr/bin/env python3
"""Check the corrected server through its UDP interface, including recovery from a crash.

Usage: test_server_fix.py <demo-project-dir> <output-dir>
Expects VAN3TWIN_SCENE, VAN3TWIN_FIX_LOS, VAN3TWIN_NODE_Z_IS_ANTENNA=1 and VAN3TWIN_ANTENNA_Z in the
environment. Node height 1.8 m with offset 1.05 m must give a mesh centre at 0.75 m and an antenna
at 1.8 m, which is compared with a direct Sionna computation of that geometry.
"""
import socket
import subprocess
import sys
import time
from pathlib import Path

import numpy as np

from common import mi
from sionna.rt import PathSolver, PlanarArray, Receiver, Transmitter, load_scene

project, out = Path(sys.argv[1]), Path(sys.argv[2])
out.mkdir(parents=True, exist_ok=True)
NODE_Z, OFFSET = 1.8, 1.05


def direct(a, b, antenna_z=NODE_Z):
    scene = load_scene(str(project / "sionna/scene.xml"), merge_shapes_exclude_regex="car")
    scene.frequency = 5.89e9  # The server default; Sionna would otherwise use 3.5 GHz.
    scene.tx_array = scene.rx_array = PlanarArray(num_rows=1, num_cols=1, vertical_spacing=2.5,
                                                  horizontal_spacing=2.5, pattern="iso", polarization="V")
    # The same two transmitters and two receivers as the server. Diffuse paths are off on both
    # sides because they are random, which would hide the geometry in a coherent sum.
    for index, p in enumerate((a, b), 1):
        scene.get(f"car_{index}").position = [p[0], p[1], NODE_Z - OFFSET]
        scene.get(f"car_{index}").orientation = [2 * np.pi, 0, 0]  # What the server computes for heading 90.
        scene.add(Transmitter(f"car_{index}_tx_antenna", position=[p[0], p[1], antenna_z]))
        scene.add(Receiver(f"car_{index}_rx_antenna", position=[p[0], p[1], antenna_z]))
    paths = PathSolver()(scene=scene, max_depth=3, max_num_paths_per_src=10000, samples_per_src=10000, los=True, specular_reflection=True, diffuse_reflection=False,
                         refraction=True, synthetic_array=True, seed=42)
    a_real, a_imag = paths.a
    # A coherent sum, as in the server's get_path_loss (despite its "uncoherent" comment).
    return -10 * np.log10(np.abs(np.sum((a_real.numpy() + 1j * a_imag.numpy())[1, 0, 0, 0, :])) ** 2)


proxy = subprocess.Popen([sys.executable, "-u", "/workspace/ivb/sionna_proxy.py", "3", str(out),
                          "--disable-diffuse-reflection"],
                         stdout=subprocess.PIPE, text=True)
assert proxy.stdout.readline().strip() == "Proxy listening"
sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
sock.connect(("127.0.0.1", 8103))
sock.settimeout(600)


def ask(message):
    sock.send(message.encode())
    return sock.recv(200).decode()


def place(a, b):
    for vehicle, p in (("veh1", a), ("veh2", b)):
        assert ask(f"LOC_UPDATE:{vehicle},{p[0]},{p[1]},{NODE_Z},90,0,0,0") == f"LOC_CONFIRM:{vehicle}"


def measure():
    gain = float(ask("CALC_REQUEST_PATHGAIN:veh1,veh2").split(":")[1])
    return gain, ask("CALC_REQUEST_LOS:veh1,veh2").split(":")[1]


failures = 0


def check(ok, text):
    global failures
    failures += not ok
    print("ok  " if ok else "FAIL", text, flush=True)


try:
    clear, blocked = ((0, -1), (100, -1)), ((0, 50), (200, 50))
    place(*clear)
    gain, los = measure()
    expected = direct(*clear)
    print(f"clear link: server {gain:.2f} dB, direct {expected:.2f} dB, "
          f"direct with a 3.3 m antenna {direct(*clear, 3.3):.2f} dB, los {los}")
    check(abs(gain - expected) < 0.1, "ray-traced antenna is at the node height, mesh centre at 0.75 m")
    check(los == "[True]", "clear link is LOS")

    place(*blocked)
    gain_blocked, los = measure()
    expected = direct(*blocked)
    print(f"blocked link: server {gain_blocked:.2f} dB, direct {expected:.2f} dB, los {los}")
    check(abs(gain_blocked - expected) < 0.1, "blocked link matches the direct computation")
    check(los == "[False]", "blocked link is not LOS")

    pids = subprocess.run(["pgrep", "-f", "sionna_server.py"], capture_output=True, text=True).stdout.split()
    subprocess.run(["kill", "-9", *pids])
    time.sleep(1)
    again, los = measure()
    print(f"after kill -9: server {again:.2f} dB, los {los}")
    check(abs(again - gain_blocked) < 1e-3, "same result from the replacement server")
    check(los == "[False]", "LOS still correct after the restart")
    check((out / "restarts.txt").read_text().count("\n") == 1, "the restart is recorded")
finally:
    proxy.terminate()
    proxy.wait()
sys.exit(1 if failures else 0)
