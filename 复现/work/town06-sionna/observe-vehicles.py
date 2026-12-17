"""Read-only per-tick observer; never ticks the world or changes controls."""
import argparse
import csv
from pathlib import Path
import signal
import threading

import carla


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--output", required=True)
    parser.add_argument("--ready", required=True)
    args = parser.parse_args()
    stop = threading.Event()
    signal.signal(signal.SIGTERM, lambda *_: stop.set())
    signal.signal(signal.SIGINT, lambda *_: stop.set())
    client = carla.Client("127.0.0.1", 2000)
    client.set_timeout(10.0)
    world = client.get_world()
    if world.get_map().name.rsplit("/", 1)[-1] != "Town06":
        raise RuntimeError("Observer expected Town06")
    lights = world.get_vehicles_light_states()
    ids = list(lights) if isinstance(lights, dict) else [item[0] for item in lights]
    actors = {actor_id: world.get_actor(actor_id) for actor_id in ids}
    actors = {key: actor for key, actor in actors.items() if actor is not None}
    if not actors:
        raise RuntimeError("No server-side vehicles found; start OpenCDA first")
    output = Path(args.output)
    output.parent.mkdir(parents=True, exist_ok=True)
    fields = ["frame", "elapsed_seconds", "relative_seconds", "actor_id",
              "x", "y", "z", "speed_mps", "throttle", "brake",
              "hand_brake", "at_traffic_light", "traffic_light_state"]
    first_time = None
    row_count = 0
    with output.open("w", newline="", buffering=1) as stream:
        writer = csv.DictWriter(stream, fieldnames=fields)
        writer.writeheader()
        stream.flush()
        Path(args.ready).write_text("OBSERVER_READY\n")
        print("OBSERVER_READY: waiting for new CARLA ticks; actors=", sorted(actors), flush=True)
        while not stop.is_set():
            try:
                snapshot = world.wait_for_tick(1.0)
            except RuntimeError:
                continue
            if snapshot.frame == 0:
                continue
            timestamp = snapshot.timestamp.elapsed_seconds
            if first_time is None:
                first_time = timestamp
            for actor_id, actor in actors.items():
                state = snapshot.find(actor_id)
                if state is None:
                    continue
                position = state.get_transform().location
                velocity = state.get_velocity()
                control = actor.get_control()
                writer.writerow({
                    "frame": snapshot.frame, "elapsed_seconds": timestamp,
                    "relative_seconds": timestamp - first_time,
                    "actor_id": actor_id, "x": position.x,
                    "y": position.y, "z": position.z,
                    "speed_mps": (velocity.x**2 + velocity.y**2 + velocity.z**2)**0.5,
                    "throttle": control.throttle, "brake": control.brake,
                    "hand_brake": control.hand_brake,
                    "at_traffic_light": actor.is_at_traffic_light(),
                    "traffic_light_state": str(actor.get_traffic_light_state()),
                })
                row_count += 1
            stream.flush()
    print("OBSERVER_STOPPED: rows=", row_count, "output=", output, flush=True)


if __name__ == "__main__":
    main()
