"""Small, dependency-free helpers for the experimental Town06 Sionna adapter."""
import math


def parse_location(message):
    if not message.startswith("LOC_UPDATE:"):
        raise ValueError("Not a LOC_UPDATE message")
    fields = message[len("LOC_UPDATE:"):].split(",")
    if len(fields) != 8:
        raise ValueError("LOC_UPDATE needs an ID and seven numeric fields")
    token = fields[0]
    actor_text = token[3:] if token.startswith("veh") else token
    if not actor_text.isdecimal():
        raise ValueError("Invalid vehicle ID: %r" % token)
    actor = int(actor_text)
    values = [float(field) for field in fields[1:]]
    if not all(math.isfinite(value) for value in values):
        raise ValueError("Non-finite vehicle state")
    return (actor, *values)


def mapped_location(x, y, z, yaw, vx, vy, vz):
    """Map CARLA coordinates and degree yaw to the right-handed scene."""
    return {"x": x, "y": -y, "z": z, "angle": -yaw,
            "v_x": vx, "v_y": -vy, "v_z": vz}


def angle_delta_degrees(new_angle, old_angle):
    return (new_angle - old_angle + 180.0) % 360.0 - 180.0


def needs_orientation_update(applied_angle, new_angle, threshold_degrees):
    """Bound proxy heading error without rebuilding geometry for tiny turns."""
    return (applied_angle is None or
            abs(angle_delta_degrees(new_angle, applied_angle)) >= threshold_degrees)


def has_moved(old, new, position_threshold, angle_threshold_degrees):
    if old is None:
        return True
    if any(abs(new[key] - old[key]) >= position_threshold for key in ("x", "y", "z")):
        return True
    return abs(angle_delta_degrees(new["angle"], old["angle"])) >= angle_threshold_degrees
