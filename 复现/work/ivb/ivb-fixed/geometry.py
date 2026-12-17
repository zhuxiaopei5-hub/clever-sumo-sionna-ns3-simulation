"""Observe direct-ray intersections in the same cached mesh state as the RT query."""
import csv
import functools
import json
import os
import re
from pathlib import Path

import mitsuba as mi
import numpy as np


def count_nonzero_paths(rays):
    coefficients = np.asarray(rays.get('path_coefficients', []), dtype=np.complex128)
    return int(np.count_nonzero(np.isfinite(coefficients) & (coefficients != 0)))


def classify(scene, start, end, endpoints=()):
    """Intersect the segment with actual triangles; distinguish static and vehicle blockers."""
    start, end = np.array(start, dtype=float), np.array(end, dtype=float)
    delta = end - start
    distance = float(np.linalg.norm(delta))
    if distance < 1e-4:
        return {'classification': 'coincident', 'blockers': [], 'static_shapes': []}
    direction = delta / distance
    offset = 1e-4
    vehicles, static = set(), set()
    for _ in range(128):
        ray = mi.Ray3f(o=mi.Point3f(start + direction * offset), d=mi.Vector3f(direction))
        ray.maxt = distance - offset - 1e-4
        hit = scene.mi_scene.ray_intersect(ray)
        if not bool(hit.is_valid()[0]):
            break
        shape = hit.shape[0].id()
        match = re.search(r'car_(\d+)', shape)
        if match:
            car = int(match[1])
            if car not in endpoints:
                vehicles.add(car)
        else:
            static.add(shape)
        offset += float(hit.t[0]) + 1e-4
        if offset >= distance - 1e-4:
            break
    else:
        raise RuntimeError('Too many segment intersections; geometry classification incomplete')
    kind = 'NLOS-static' if static else 'NLOSv' if vehicles else 'LOS'
    return {'classification': kind, 'blockers': sorted(vehicles), 'static_shapes': sorted(static)}


def install(server):
    out = Path(os.environ['IVB_DIAG_DIR'])
    handle = (out / 'sionna_geometry.csv').open('a', buffering=1)
    writer = csv.DictWriter(handle, fieldnames=[
        'time_ns', 'request', 'tx', 'rx', 'epoch', 'classification',
        'blockers', 'static_shapes', 'rt_los'])
    if handle.tell() == 0:
        writer.writeheader()
    snapshots = (out / 'geometry_snapshots.jsonl').open('a', buffering=1)
    audit = None
    if os.environ.get('IVB_PATHLOSS_AUDIT') == '1':
        audit_handle = (out / 'pathloss_audit.csv').open('a', buffering=1)
        audit = csv.DictWriter(audit_handle, fieldnames=['time_ns', 'tx', 'rx', 'epoch',
            'classification', 'path_loss_db', 'valid_path_count', 'no_valid_paths',
            'placeholder_300db', 'audit_version'])
        if audit_handle.tell() == 0:
            audit.writeheader()
    epoch = 0
    cache = {}
    last_time = None
    written = set()
    audited = set()
    compute = server.compute_rays
    offsets = json.loads(os.environ.get('IVB_ANTENNA_OFFSETS', '{}'))

    @functools.wraps(compute)
    def compute_observed(state):
        nonlocal epoch
        result = compute(state)
        epoch += 1
        cache.clear()
        snapshots.write(json.dumps({'pid': os.getpid(), 'epoch': epoch,
            'positions': state['sionna_location_db'],
            'antenna_displacement': state['antenna_displacement']}) + '\n')
        return result
    server.compute_rays = compute_observed

    def wrap(function):
        @functools.wraps(function)
        def observed(message, state):
            nonlocal last_time
            result = function(message, state)
            match = re.search(r'DIAG_TIME_NS=(\d+)', message)
            if match is None:
                return result
            names = message.split(':', 1)[1].split(',')[:2]
            ids = [int(n.replace('veh', '')) for n in names]
            if not all(i in state['sionna_location_db'] for i in ids) or ids[0] == ids[1]:
                return result
            pair = tuple(sorted(ids))
            if match[1] != last_time:
                written.clear(); audited.clear(); last_time = match[1]
            if pair not in cache:
                positions = []
                for i in pair:
                    p = state['sionna_location_db'][i]
                    displacement = list(state['antenna_displacement'])
                    displacement[2] = float(offsets.get(str(i), displacement[2]))
                    positions.append(np.array([p['x'], p['y'], p['z']]) + displacement)
                cache[pair] = classify(state['scene'], *positions, endpoints=pair)
            entry = dict(cache[pair])
            rays = state['rays_cache'].get(f'car_{ids[0]}', {}).get(f'car_{ids[1]}', {})
            audit_key = (tuple(ids), epoch)
            if audit is not None and message.startswith('CALC_REQUEST_PATHGAIN:') and audit_key not in audited:
                audited.add(audit_key)
                count = count_nonzero_paths(rays)
                audit.writerow({'time_ns': match[1], 'tx': f'veh{ids[0]}', 'rx': f'veh{ids[1]}',
                    'epoch': f'{os.getpid()}:{epoch}', 'classification': entry['classification'],
                    'path_loss_db': result, 'valid_path_count': count, 'no_valid_paths': int(count == 0),
                    'placeholder_300db': int(float(result) == 300.0), 'audit_version': 2})
            write_key = (message.split(':', 1)[0], tuple(ids), epoch)
            if write_key in written:
                return result
            written.add(write_key)
            writer.writerow({'time_ns': match[1], 'request': message.split(':', 1)[0],
                'tx': f'veh{ids[0]}', 'rx': f'veh{ids[1]}', 'epoch': f'{os.getpid()}:{epoch}',
                'classification': entry['classification'],
                'blockers': ':'.join(map(str, entry['blockers'])),
                'static_shapes': ':'.join(entry['static_shapes']),
                'rt_los': int(any(rays.get('is_los', [])))})
            return result
        return observed
    for name in ('manage_path_loss_request', 'manage_delay_request', 'manage_los_request'):
        setattr(server, name, wrap(getattr(server, name)))

