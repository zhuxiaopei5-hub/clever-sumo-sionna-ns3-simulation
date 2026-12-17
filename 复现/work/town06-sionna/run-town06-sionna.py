"""Town06 adapter for the existing VaN3Twin Sionna UDP service.

Scope: exported static Town06 geometry and moving isotropic antennas.
Dynamic vehicle bodies, Doppler, and calibrated material classes are not added.
The original server's UDP protocol and channel aggregation policy are retained.
"""
from pathlib import Path
import importlib.util
import math
import sys
import time

import numpy as np


def manage_town06_location(message, state):
    """Convert raw CARLA coordinates exactly once and invalidate moved antennas."""
    try:
        fields = message[len("LOC_UPDATE:"):].split(",")
        if len(fields) != 8:
            raise ValueError("LOC_UPDATE needs an ID and seven numeric fields")
        token = fields[0]
        actor = int(token[3:] if token.startswith("veh") else token)
        if actor < 0:
            raise ValueError("Negative actor ID")
        x, y, z, yaw, vx, vy, vz = map(float, fields[1:])
        if not all(math.isfinite(value) for value in (x, y, z, yaw, vx, vy, vz)):
            raise ValueError("Non-finite vehicle state")
        mapped = {"x": x, "y": -y, "z": z, "angle": -yaw,
                  "v_x": vx, "v_y": -vy, "v_z": vz}
        state["SUMO_live_location_db"][actor] = mapped
        old = state["sionna_location_db"].get(actor)
        changed = old is None
        if old is not None:
            changed = any(abs(mapped[key] - old[key]) >= state["position_threshold"]
                          for key in ("x", "y", "z"))
            angle_difference = abs((mapped["angle"] - old["angle"] + 180) % 360 - 180)
            changed |= angle_difference >= state["angle_threshold"]
        if changed:
            state["sionna_location_db"][actor] = dict(mapped)
            state["rays_cache"].clear()
            state["path_loss_cache"].clear()
            state.get("delay_cache", {}).clear()
            for suffix in ("tx_antenna", "rx_antenna"):
                name = f"car_{actor}_{suffix}"
                if state["scene"].get(name) is not None:
                    state["scene"].remove(name)
        if state["verbose"]:
            print(f"TOWN06_LOC,id={token},carla=({x},{y},{z}),"
                  f"model=({mapped['x']},{mapped['y']},{mapped['z']}),"
                  f"updated={changed}", flush=True)
        return actor
    except (ValueError, IndexError) as error:
        print(f"TOWN06_LOCATION_ERROR: {error}", flush=True)
        return None


def actor_name(antenna_name, suffix):
    if not antenna_name.startswith("car_") or not antenna_name.endswith(suffix):
        raise ValueError(f"Unexpected antenna name: {antenna_name}")
    return antenna_name[:-len(suffix)]


def match_town06_paths(paths, state):
    """Map single-element antenna tensors by device order, filtering padding."""
    start = time.time()
    # Sionna 1.0.1 Scene.sources/targets iterate these dictionaries in order.
    tx_names = [actor_name(name, "_tx_antenna") for name in state["scene"].transmitters]
    rx_names = [actor_name(name, "_rx_antenna") for name in state["scene"].receivers]
    nrx, ntx = len(rx_names), len(tx_names)
    delays = np.asarray(paths.tau, dtype=float)
    if not nrx or not ntx or delays.size % (nrx * ntx):
        raise ValueError("Unexpected antenna tensor dimensions")
    count = delays.size // (nrx * ntx)
    shape = (nrx, ntx, count)
    delays = delays.reshape(shape)
    valid = np.asarray(paths.valid, dtype=bool).reshape(shape)
    real, imag = paths.a
    coefficients = (np.asarray(real) + 1j * np.asarray(imag)).reshape(shape)
    interactions = np.asarray(paths.interactions, dtype=np.uint32)
    depth = interactions.shape[0]
    interactions = interactions.reshape(depth, nrx, ntx, count)
    matched = {}
    for tx_index, tx_name in enumerate(tx_names):
        matched[tx_name] = {}
        for rx_index, rx_name in enumerate(rx_names):
            if tx_name == rx_name:
                continue
            mask = valid[rx_index, tx_index]
            kinds = interactions[:, rx_index, tx_index, :][:, mask]
            has_los = bool(np.any(np.all(kinds == 0, axis=0)))
            matched[tx_name][rx_name] = {
                "path_coefficients": [coefficients[rx_index, tx_index, mask]],
                "delays": [delays[rx_index, tx_index, mask]],
                "is_los": [has_los],
            }
    if state["verbose"]:
        print(f"TOWN06_MATCH,tx={ntx},rx={nrx},"
              f"elapsed_ms={(time.time() - start) * 1000:.3f}", flush=True)
    return matched


def main():
    import fcntl
    lock = open("/tmp/town06-sionna-server.lock", "a")
    try:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except BlockingIOError:
        raise SystemExit("Town06 Sionna 服务已运行，请勿重复启动")

    import mitsuba as mi
    import drjit as dr
    mi.set_variant("llvm_ad_mono_polarized")
    for name in ("SymbolicLoops", "SymbolicConditionals", "SymbolicCalls"):
        dr.set_flag(getattr(dr.JitFlag, name), False)

    script = Path("/home/sim/VaN3Twin/ns-3-dev/src/sionna/sionna_v1_server_script.py")
    scene_file = Path(__file__).resolve().parent / "rf-merged/scene.xml"
    if not script.is_file() or not scene_file.is_file():
        raise SystemExit("Required server source or premerged Town06 scene is missing")
    # The live server must contain the raw-ID acknowledgement repair already made.
    source = script.read_text()
    if 'message[len("LOC_UPDATE:"):].split(",", 1)[0]' not in source:
        raise SystemExit("LOC_CONFIRM raw-ID fix is missing in the original server")
    for argument in ("max_num_paths_per_src=sionna_structure", "samples_per_src=sionna_structure"):
        if argument not in source:
            raise SystemExit("Ray sampling arguments are not wired into the original solver")
    spec = importlib.util.spec_from_file_location("town06_original_server", script)
    server = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(server)
    original_load_scene = server.load_scene

    def load_town06(filename, **kwargs):
        if Path(filename).resolve() != scene_file.resolve():
            raise ValueError("Unexpected scene file")
        scene = original_load_scene(filename=str(scene_file), merge_shapes=False)
        print(f"TOWN06_SCENE_READY,objects={len(scene.objects)}", flush=True)
        if len(scene.objects) != 1:
            raise ValueError("Expected one premerged static mesh")
        return scene

    server.load_scene = load_town06
    server.manage_location_message = manage_town06_location
    server.match_rays_to_cars = match_town06_paths
    # Existing listeners are not killed or replaced.
    server.kill_process_using_port = lambda port, verbose=False: None
    sys.argv = [str(script), "--path-to-xml-scenario", str(scene_file),
                "--local-machine", "--port", "8103", "--gpu", "0",
                "--max-depth", "1", "--max-num-paths-per-src", "10000",
                "--samples-per-src", "10000", "--position-threshold", "0.5",
                "--disable-diffuse-reflection", "--disable-refraction",
                "--verbose", "--time-checker"]
    print("TOWN06_MODE=static_map_with_moving_antennas", flush=True)
    print("Coordinates: raw CARLA (x,y,z) -> model (x,-y,z); antenna offset +1.5m", flush=True)
    print("Dynamic vehicle-body occlusion and Doppler are not enabled.", flush=True)
    server.main()


if __name__ == "__main__":
    main()
