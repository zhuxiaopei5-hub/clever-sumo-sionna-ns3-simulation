"""Clean only the completed pilot's actors, retaining the CARLA Town06 world."""
import argparse
import os
from pathlib import Path
import re
import signal
import socket
import time


def running_processes():
    result = []
    for entry in Path("/proc").iterdir():
        if not entry.name.isdigit():
            continue
        try:
            args = entry.joinpath("cmdline").read_bytes().split(b"\0")
            args = [part.decode() for part in args if part]
            status = entry.joinpath("stat").read_text().rsplit(") ", 1)[1].split()[0]
        except (OSError, ValueError, UnicodeError):
            continue
        if args and status != "Z":
            result.append((int(entry.name), args))
    return result


def matching(role):
    found = []
    for pid, args in running_processes():
        executable = Path(args[0]).name
        if role == "ns3":
            if executable in ("ns3-dev-v2v-carla-80211p-optimized",
                              "ns3-dev-v2v-carla-nrv2x-optimized"):
                found.append(pid)
            continue
        if not executable.startswith("python"):
            continue
        if role == "sionna" and any(arg in (
                "/workspace/town06-sionna/run-town06-sionna.py",
                "/workspace/town06-sionna/run-town06-sionna-dynamic.py")
                for arg in args[1:]):
            found.append(pid)
        if role == "opencda":
            if not any(arg in ("opencda.py", "/home/sim/OpenCDA/opencda.py") for arg in args[1:]):
                continue
            scenario = any(args[i] in ("-t", "--test_scenario") and
                           i + 1 < len(args) and args[i + 1] == "ms_van3t_example"
                           for i in range(len(args)))
            if scenario:
                try:
                    cwd = Path(f"/proc/{pid}/cwd").resolve()
                except OSError:
                    continue
                if cwd == Path("/home/sim/OpenCDA"):
                    found.append(pid)
    return found


def signal_processes(role, sig):
    for pid in matching(role):
        print(f"Stopping {role}: PID={pid}, signal={sig.name}", flush=True)
        try:
            os.kill(pid, sig)
        except ProcessLookupError:
            pass


def wait_stopped(role, seconds):
    deadline = time.monotonic() + seconds
    while matching(role) and time.monotonic() < deadline:
        time.sleep(.1)
    return not matching(role)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("run_dir", type=Path)
    args = parser.parse_args()
    run_dir = args.run_dir.resolve()
    run_dir.relative_to(Path("/workspace/results"))
    # Current VaN3Twin output can identify managed actors by the per-actor CAM
    # CSV filenames (e.g. cam-246-CAM.csv); older builds used INFO-<id> lines.
    expected_ids = set()
    for path in run_dir.glob("cam-*-CAM.csv"):
        match = re.fullmatch(r"cam-(\d+)-CAM\.csv", path.name)
        if match:
            expected_ids.add(int(match.group(1)))
    if not expected_ids:
        expected_ids = {int(value) for value in re.findall(
            r"INFO-(\d+),CAM-SENT:", (run_dir / "ns3.log").read_text())}
    if not expected_ids:
        raise RuntimeError("No pilot-owned actor IDs found; no cleanup performed")
    if matching("ns3"):
        raise RuntimeError("An ns-3 CARLA example is still running; no cleanup performed")

    import carla
    client = carla.Client("127.0.0.1", 2000)
    client.set_timeout(20.0)
    world = client.get_world()
    if world.get_map().name.rsplit("/", 1)[-1] != "Town06":
        raise RuntimeError("Expected the existing Town06 world; no cleanup performed")
    states = world.get_vehicles_light_states()
    actual_ids = set(states) if isinstance(states, dict) else {row[0] for row in states}
    if actual_ids - expected_ids:
        raise RuntimeError(f"Found vehicles outside this pilot: {sorted(actual_ids - expected_ids)}")
    print("Pilot-owned vehicle IDs:", sorted(expected_ids), flush=True)

    # The completed ns-3 program leaves these manually launched services alive.
    signal_processes("opencda", signal.SIGINT)
    if not wait_stopped("opencda", 5):
        signal_processes("opencda", signal.SIGTERM)
        if not wait_stopped("opencda", 5):
            raise RuntimeError("OpenCDA did not exit; world cleanup stopped")
    if matching("sionna"):
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as sock:
            sock.sendto(b"SHUTDOWN_SIONNA", ("127.0.0.1", 8103))
        if not wait_stopped("sionna", 5):
            signal_processes("sionna", signal.SIGTERM)
            if not wait_stopped("sionna", 5):
                raise RuntimeError("Sionna did not exit; world cleanup stopped")

    # Retain the loaded map: no load_world/reload_world call is made here.
    world = client.get_world()
    if world.get_map().name.rsplit("/", 1)[-1] != "Town06":
        raise RuntimeError("Map changed during service cleanup")
    states = world.get_vehicles_light_states()
    remaining = set(states) if isinstance(states, dict) else {row[0] for row in states}
    if remaining - expected_ids:
        raise RuntimeError("Unexpected vehicles appeared; world settings left unchanged")
    settings = world.get_settings()
    settings.synchronous_mode = False
    settings.fixed_delta_seconds = None
    world.apply_settings(settings)
    client.get_trafficmanager(8000).set_synchronous_mode(False)
    world.wait_for_tick(5.0)

    destroyed_sensors = 0
    for actor in world.get_actors().filter("sensor.*"):
        parent = actor.parent
        if parent is not None and parent.id in expected_ids:
            if actor.is_listening:
                actor.stop()
            destroyed_sensors += bool(actor.destroy())
    destroyed_vehicles = 0
    for actor_id in sorted(remaining):
        actor = world.get_actor(actor_id)
        if actor is not None:
            destroyed_vehicles += bool(actor.destroy())
    states = world.get_vehicles_light_states()
    if len(states):
        raise RuntimeError("Vehicle cleanup is incomplete; do not start another OpenCDA instance")
    print("Destroyed remaining pilot vehicles:", destroyed_vehicles, flush=True)
    print("Destroyed attached sensors:", destroyed_sensors, flush=True)
    print("CARLA_MAP:", world.get_map().name, flush=True)
    print("SERVER_VEHICLE_COUNT:", len(states), flush=True)
    print("SYNCHRONOUS_MODE:", world.get_settings().synchronous_mode, flush=True)
    print("PILOT_RESET_OK", flush=True)


if __name__ == "__main__":
    main()
