"""Experimental Town06 Sionna service with moving low-poly vehicle bodies.

This branch keeps the verified static-map server intact. Its 2.0 m antenna
offset clears the 1.8 m proxy roof; it is not an official 1.5 m comparison.
"""
import fcntl
import importlib.util
import math
import os
from pathlib import Path
import sys
import time

from run_town06_dynamic_support import (parse_location, mapped_location,
                                        needs_orientation_update, has_moved)


BASE = Path(__file__).resolve().parent
SCENE = Path(os.environ.get(
    "TOWN06_DYNAMIC_SCENE", str(BASE / "rf-dynamic-slots/scene.xml"))).resolve()
SOURCE = Path("/home/sim/VaN3Twin/ns-3-dev/src/sionna/sionna_v1_server_script.py")
SLOT_COUNT = 20
CAR_CENTER_OFFSET_M = 0.9
ANTENNA_OFFSET_M = 1.5
ORIENTATION_THRESHOLD_DEG = 1.0


def import_file(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def main():
    lock = open("/tmp/town06-sionna-server.lock", "a")
    try:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except BlockingIOError:
        raise SystemExit("Town06 Sionna 服务已运行；请先停止旧服务")

    import mitsuba as mi
    import drjit as dr
    mi.set_variant("llvm_ad_mono_polarized")
    for name in ("SymbolicLoops", "SymbolicConditionals", "SymbolicCalls"):
        dr.set_flag(getattr(dr.JitFlag, name), False)

    if not SCENE.is_file() or not SOURCE.is_file():
        raise SystemExit("Town06 dynamic scene or Sionna server source is missing")
    source = SOURCE.read_text()
    if 'message[len("LOC_UPDATE:"):].split(",", 1)[0]' not in source:
        raise SystemExit("LOC_CONFIRM raw-ID fix is missing in original server")
    for argument in ("max_num_paths_per_src=sionna_structure", "samples_per_src=sionna_structure"):
        if argument not in source:
            raise SystemExit("Original solver is missing ray-sampling arguments")

    server = import_file("town06_dynamic_original_server", SOURCE)
    static = import_file("town06_static_adapter", BASE / "run-town06-sionna.py")
    original_load_scene = server.load_scene
    original_compute_rays = server.compute_rays
    slots = []
    assigned = {}
    applied_heading = {}

    def load_dynamic(filename, **kwargs):
        if Path(filename).resolve() != SCENE.resolve():
            raise ValueError("Unexpected scene file")
        scene = original_load_scene(filename=str(SCENE), merge_shapes=False)
        if len(scene.objects) != SLOT_COUNT + 1:
            raise ValueError("Expected one static mesh and %d vehicle meshes; got %d" %
                             (SLOT_COUNT, len(scene.objects)))
        for slot in range(1, SLOT_COUNT + 1):
            car = scene.get("car_%d" % slot)
            if car is None:
                car = scene.get("mesh-car_%d" % slot)
            if car is None:
                raise ValueError("Missing XML vehicle slot %d" % slot)
            car.position = [10000.0 + slot * 10.0, 10000.0, 1000.0]
            car.orientation = [0.0, 0.0, 0.0]
            slots.append(car)
        print("TOWN06_DYNAMIC_SCENE_READY,objects=%d,slots=%d" %
              (len(scene.objects), len(slots)), flush=True)
        return scene

    def manage_dynamic_location(message, state):
        try:
            actor, x, y, z, yaw, vx, vy, vz = parse_location(message)
            if actor == 0:
                return actor  # ns-3 origin sentinel has no vehicle body.
            if actor not in assigned and len(assigned) >= len(slots):
                raise RuntimeError("Vehicle slot capacity exceeded: %d" % len(slots))
            mapped = mapped_location(x, y, z, yaw, vx, vy, vz)
            state["SUMO_live_location_db"][actor] = mapped
            old = state["sionna_location_db"].get(actor)
            changed = has_moved(old, mapped, state["position_threshold"],
                                ORIENTATION_THRESHOLD_DEG)
            if changed:
                if actor not in assigned:
                    assigned[actor] = len(assigned)
                    print("TOWN06_SLOT_ASSIGN,actor=%d,slot=%d" %
                          (actor, assigned[actor] + 1), flush=True)
                car = slots[assigned[actor]]
                update_start = time.perf_counter()
                position_changed = old is None or any(
                    abs(mapped[key] - old[key]) > 1e-9 for key in ("x", "y", "z"))
                orientation_changed = needs_orientation_update(
                    applied_heading.get(actor), mapped["angle"],
                    ORIENTATION_THRESHOLD_DEG)
                if position_changed:
                    car.position = [float(x), float(-y), float(z + CAR_CENTER_OFFSET_M)]
                position_done = time.perf_counter()
                if orientation_changed:
                    car.orientation = [math.radians(float(-yaw)), 0.0, 0.0]
                    applied_heading[actor] = mapped["angle"]
                orientation_done = time.perf_counter()
                state["sionna_location_db"][actor] = dict(mapped)
                state["rays_cache"].clear()
                state["path_loss_cache"].clear()
                state["delay_cache"].clear()
                for suffix in ("tx_antenna", "rx_antenna"):
                    name = "car_%d_%s" % (actor, suffix)
                    if state["scene"].get(name) is not None:
                        state["scene"].remove(name)
                if state["time_checker"]:
                    invalidation_done = time.perf_counter()
                    print("TOWN06_DYNAMIC_TIMING,actor=%d,position_changed=%s,orientation_changed=%s,position_ms=%.3f,orientation_ms=%.3f,invalidation_ms=%.3f,total_ms=%.3f" %
                          (actor, position_changed, orientation_changed,
                           (position_done - update_start) * 1000,
                           (orientation_done - position_done) * 1000,
                           (invalidation_done - orientation_done) * 1000,
                           (invalidation_done - update_start) * 1000), flush=True)
            if state["verbose"]:
                print("TOWN06_DYNAMIC_LOC,actor=%d,slot=%d,updated=%s,pos=(%.3f,%.3f,%.3f),yaw_deg=%.3f" %
                      (actor, assigned.get(actor, -1) + 1, changed,
                       mapped["x"], mapped["y"], mapped["z"], mapped["angle"]),
                      flush=True)
            return actor
        except (ValueError, IndexError) as error:
            print("TOWN06_DYNAMIC_LOC_ERROR: %s" % error, flush=True)
            return None

    def compute_dynamic_rays(state):
        state["antenna_displacement"] = [0.0, 0.0, ANTENNA_OFFSET_M]
        return original_compute_rays(state)

    server.load_scene = load_dynamic
    server.manage_location_message = manage_dynamic_location
    server.match_rays_to_cars = static.match_town06_paths
    server.compute_rays = compute_dynamic_rays
    server.kill_process_using_port = lambda port, verbose=False: None
    sys.argv = [str(SOURCE), "--path-to-xml-scenario", str(SCENE),
                "--local-machine", "--port", "8103", "--gpu", "0",
                "--max-depth", "1", "--max-num-paths-per-src", "10000",
                "--samples-per-src", "10000", "--position-threshold", "3.0",
                "--disable-diffuse-reflection", "--disable-refraction",
                "--verbose", "--time-checker"]
    print("TOWN06_MODE=experimental_moving_car_proxies", flush=True)
    print("TOWN06_POSITION_THRESHOLD_M=3.0 (matches the upstream server default)", flush=True)
    print("TOWN06_ORIENTATION_THRESHOLD_DEG=1.0 (maximum proxy heading error)", flush=True)
    print("Proxy roof=1.8 m; antenna height=1.5 m; original height=1.5 m.", flush=True)
    print("No Doppler, lifecycle deletion, calibrated CARLA meshes or materials.", flush=True)
    server.main()


if __name__ == "__main__":
    main()
