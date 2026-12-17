#!/usr/bin/env python3
"""Run one case inside the existing container; keep old runs, own only our child processes."""
import argparse
from datetime import datetime, timezone
import fcntl
import hashlib
import json
import os
from pathlib import Path
import signal
import subprocess
import time
import xml.etree.ElementTree as ET

HERE = Path(__file__).resolve().parent
ROOT = Path('/home/sim/VaN3Twin/ns-3-dev')
BIN = ROOT / 'build/src/automotive/examples/ns3-dev-v2v-coexistence-80211p-nrv2x-optimized'
PYTHON = '/home/sim/venvs/sionna101/bin/python'


def stop(proc):
    if proc is None or proc.poll() is not None:
        return
    os.killpg(proc.pid, signal.SIGTERM)
    try:
        proc.wait(timeout=8)
    except subprocess.TimeoutExpired:
        os.killpg(proc.pid, signal.SIGKILL)
        proc.wait()


def main():
    p = argparse.ArgumentParser()
    p.add_argument('case', choices=['A2', 'A3', 'B', 'C'])
    p.add_argument('output', type=Path)
    p.add_argument('--sim-time', type=float, default=50)
    p.add_argument('--seed', type=int, default=1)
    p.add_argument('--depth', type=int, default=5)
    p.add_argument('--limit', type=int, default=14400)
    p.add_argument('--project', type=Path)
    p.add_argument('--no-diagnostics', action='store_true')
    p.add_argument('--binary', type=Path, help='An explicitly separate diagnostic executable')
    args = p.parse_args()
    lock = open('/tmp/ivb-diagnostics.lock', 'w')
    fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
    out = args.output.resolve()
    if out.exists() and any(out.iterdir()):
        existing_file = out / 'metadata.json'
        existing = json.loads(existing_file.read_text()) if existing_file.exists() else {}
        expected_binary = args.binary.resolve() if args.binary else BIN
        expected_scene = (args.project.resolve() / 'sionna/scene.xml' if args.project else
                          ROOT / 'src/sionna/scenarios/SionnaCircleScenario/scene.xml')
        same = (existing.get('case') == args.case and existing.get('seed') == args.seed and
                existing.get('sim_time') == args.sim_time and existing.get('depth') == args.depth and
                existing.get('scene') == str(expected_scene) and
                existing.get('binary_sha256') == hashlib.sha256(expected_binary.read_bytes()).hexdigest())
        if same and (out / 'DONE').exists():
            print(json.dumps({'reused_completed_run': str(out)}), flush=True)
            return
        heartbeat = out / 'HEARTBEAT'
        if same and heartbeat.exists() and time.time() - heartbeat.stat().st_mtime < 120:
            print(json.dumps({'waiting_for_existing_run': str(out)}), flush=True)
            deadline = time.monotonic() + args.limit
            while not (out / 'DONE').exists():
                if ((out / 'FAILED').exists() or time.time() - heartbeat.stat().st_mtime > 120 or
                        time.monotonic() > deadline):
                    raise SystemExit(f'Existing run is no longer healthy: {out}')
                time.sleep(5)
            print(json.dumps({'reused_completed_run': str(out)}), flush=True)
            return
        raise SystemExit(f'Refusing to overwrite existing run: {out}')
    out.mkdir(parents=True, exist_ok=True)
    env = dict(os.environ)
    env.update(DRJIT_LIBLLVM_PATH='/lib/x86_64-linux-gnu/libLLVM-14.so.1',
        CUDA_VISIBLE_DEVICES='-1', TF_CPP_MIN_LOG_LEVEL='3', NODE_ALTITUDE='1.8',
        VAN3TWIN_ANTENNA_Z='1.05', VAN3TWIN_NODE_Z_IS_ANTENNA='1',
        VAN3TWIN_FIX_LOS='1', VAN3TWIN_NO_VELOCITY='1', VAN3TWIN_DRJIT_THREADS='4',
        IVB_COMMON_FREQUENCY_HZ='5900000000', IVB_PATHLOSS_AUDIT='1',
        LD_LIBRARY_PATH=str(ROOT / 'build/lib') + ':' + env.get('LD_LIBRARY_PATH', ''))
    env['PATH'] = '/home/sim/venvs/sumo118/bin:' + env['PATH']
    env['SUMO_HOME'] = '/home/sim/venvs/sumo118/lib/python3.10/site-packages/sumo'
    env.pop('VAN3TWIN_LOS_ONLY', None)
    if args.case in ('A3', 'B'):
        env['VAN3TWIN_LOS_ONLY'] = '1'
    if args.no_diagnostics:
        env.pop('IVB_DIAG_DIR', None)
    else:
        env['IVB_DIAG_DIR'] = str(out)
    cwd = ROOT
    position_threshold = 3.0
    scene = ROOT / 'src/sionna/scenarios/SionnaCircleScenario/scene.xml'
    if args.project:
        project = args.project.resolve()
        scene = project / 'sionna/scene.xml'
        cwd = project / '.cwd'
        links = cwd / 'src/automotive/examples'
        links.mkdir(parents=True, exist_ok=True)
        link = links / 'sumo_files_v2v_map'
        if not link.exists():
            link.symlink_to(project / 'sumo', target_is_directory=True)
        antenna_file = project / 'antennas.json'
        if antenna_file.exists():
            antennas = json.loads(antenna_file.read_text())
            env['IVB_ANTENNA_HEIGHTS'] = ','.join(f'veh{k}:{v["height"]}' for k, v in antennas.items())
            env['IVB_ANTENNA_OFFSETS'] = json.dumps({k: v['offset'] for k, v in antennas.items()})
        geometry_file = project / 'vehicle_geometry.json'
        if geometry_file.exists():
            vehicle_geometry = json.loads(geometry_file.read_text())
            env['IVB_VEHICLE_LENGTHS'] = json.dumps({k: v['length'] for k, v in vehicle_geometry.items()})
        simulation_file = project / 'simulation.json'
        if simulation_file.exists():
            position_threshold = float(json.loads(simulation_file.read_text())['position_threshold_m'])
    env['VAN3TWIN_SCENE'] = str(scene)
    selected_binary = args.binary.resolve() if args.binary else BIN
    if args.binary and selected_binary.name.endswith('wide-capture-350'):
        env['IVB_PATHLOSS_AUDIT'] = '1'
    cmd = [str(selected_binary), f'--sim-time={args.sim_time}', f'--RngRun={args.seed}',
        f'--rx-log={out / "rx.csv"}', f'--prr-prefix={out / "prr"}',
        '--altitude=1.8', '--interference=' + ('false' if args.case == 'A3' else 'true')]
    if args.case in ('A3', 'B', 'C'):
        cmd += ['--sionna=true', '--sionna-local-machine=true', '--sionna-server-ip=127.0.0.1']
    metadata = {'case': args.case, 'seed': args.seed, 'sim_time': args.sim_time, 'depth': args.depth,
        'scene': str(scene), 'scene_sha256': hashlib.sha256(scene.read_bytes()).hexdigest(),
        'binary_sha256': hashlib.sha256(selected_binary.read_bytes()).hexdigest(),
        'binary_variant': selected_binary.name if args.binary else 'original-max-loss-120',
        'patch_manifest': json.loads((HERE / 'patch-manifest.json').read_text()),
        'base_patch_manifest': json.loads((HERE / 'base-patch-manifest.json').read_text()),
        'experiment_revision': 'physical-dispatch-and-semantic-message-v2',
        'common_frequency_hz': 5900000000,
        'position_threshold_m': position_threshold,
        'project_configs_sha256': {f.name: hashlib.sha256(f.read_bytes()).hexdigest()
            for f in sorted(args.project.resolve().glob('*.json'))} if args.project else {},
        'configured_vehicles': {v.attrib['id']: ('NR-V2X' if int(v.attrib['id'][3:]) % 2 else 'DSRC')
            for v in ET.parse((args.project.resolve() / 'sumo' if args.project else
                ROOT / 'src/automotive/examples/sumo_files_v2v_map') / 'cars.rou.xml').getroot().findall('vehicle')},
        'scene_assets_sha256': {str(f.relative_to(scene.parent)): hashlib.sha256(f.read_bytes()).hexdigest()
            for f in sorted(scene.parent.rglob('*.ply'))},
        'sumo_inputs_sha256': {f.name: hashlib.sha256(f.read_bytes()).hexdigest()
            for f in sorted((args.project.resolve() / 'sumo' if args.project else
                ROOT / 'src/automotive/examples/sumo_files_v2v_map').iterdir())
            if f.is_file() and f.suffix in ('.xml', '.cfg')},
        'runtime_libraries_sha256': {f.name: hashlib.sha256(f.read_bytes()).hexdigest()
            for f in sorted((ROOT / 'build/lib').glob('*.so'))
            if any('-' + name + '-' in f.name for name in ('wifi','spectrum','automotive','nr','sionna','traci','propagation','wave','core','network'))},
        'diagnostic_scripts_sha256': {name: hashlib.sha256((HERE / name).read_bytes()).hexdigest()
            for name in ('run_diagnostics.py','geometry.py','sionna_server.py','sionna_proxy.py','ivb-diagnostics.h')},
        'diagnostics': not args.no_diagnostics, 'command': cmd,
        'started_utc': datetime.now(timezone.utc).isoformat(),
        'sumo_version': subprocess.check_output(['sumo', '--version'], env=env, text=True).splitlines()[0],
        'settings': {k: v for k, v in env.items() if k.startswith(('IVB_', 'VAN3TWIN_', 'NODE_ALTITUDE'))}}
    (out / 'metadata.json').write_text(json.dumps(metadata, indent=2) + '\n')
    (out / 'HEARTBEAT').touch()
    # Reuse the existing recovery proxy, but resolve the diagnostic server beside this file.
    proxy_source = (HERE.parent / 'sionna_proxy.py').read_text()
    if not (HERE / 'sionna_proxy.py').exists():
        (HERE / 'sionna_proxy.py').write_text(proxy_source)
    proxy = run = None
    start = time.monotonic()
    try:
        if args.case in ('A3', 'B', 'C'):
            proxy_path = HERE / 'sionna_proxy.py'
            proxy_log = (out / 'proxy.log').open('w')
            proxy_command = [PYTHON, '-u', str(proxy_path), str(args.depth), str(out)]
            proxy_command += ['--position-threshold', str(position_threshold)]
            proxy = subprocess.Popen(proxy_command,
                env=env, stdout=proxy_log, stderr=subprocess.STDOUT, start_new_session=True)
            deadline = time.monotonic() + 60
            while 'Proxy listening' not in (out / 'proxy.log').read_text():
                if proxy.poll() is not None or time.monotonic() > deadline:
                    raise RuntimeError('Proxy did not become ready')
                time.sleep(0.2)
        with (out / 'ns3.log').open('w') as log:
            run = subprocess.Popen(cmd, env=env, cwd=cwd, stdout=log,
                stderr=subprocess.STDOUT, start_new_session=True)
            while run.poll() is None:
                if time.time() - (out / 'HEARTBEAT').stat().st_mtime > 10:
                    (out / 'HEARTBEAT').touch()
                if proxy is not None and proxy.poll() is not None:
                    raise RuntimeError('Proxy exited before ns-3')
                if time.monotonic() - start > args.limit:
                    raise RuntimeError('Run time limit exceeded')
                time.sleep(1)
        if run.returncode != 0 or 'Simulation time:' not in (out / 'ns3.log').read_text():
            raise RuntimeError(f'ns-3 did not finish successfully: {run.returncode}')
        metadata.update(exit_code=run.returncode, wall_seconds=time.monotonic() - start,
            finished_utc=datetime.now(timezone.utc).isoformat())
        (out / 'metadata.json').write_text(json.dumps(metadata, indent=2) + '\n')
        (out / 'DONE').touch()
        print(json.dumps({'output': str(out), 'exit_code': 0, 'wall_seconds': metadata['wall_seconds']}), flush=True)
    except BaseException as error:
        (out / 'FAILED').write_text(str(error) + '\n')
        raise
    finally:
        stop(run)
        stop(proxy)


if __name__ == '__main__':
    main()
