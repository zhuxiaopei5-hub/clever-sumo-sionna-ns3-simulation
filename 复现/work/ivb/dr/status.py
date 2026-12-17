#!/usr/bin/env python3
"""Show completion and the latest channel-query time without loading whole logs."""
from datetime import datetime, timezone
import json
from pathlib import Path

here = Path(__file__).resolve().parent
complete = 0
for group in ('main-final-50s', 'blockage-final', 'blockage-wall'):
    print(group)
    for seed in (1, 2, 3):
        for case in ('B', 'C'):
            run = here / 'runs' / group / f'{case}-seed{seed}'
            if not (run / 'metadata.json').exists():
                print(f'  {case}{seed}: pending'); continue
            meta = json.loads((run / 'metadata.json').read_text())
            state = 'DONE' if (run / 'DONE').exists() else 'FAILED' if (run / 'FAILED').exists() else 'running'
            complete += state == 'DONE'
            latest = None
            f = run / 'sionna_geometry.csv'
            if f.exists():
                with f.open('rb') as h:
                    h.seek(max(0, f.stat().st_size - 4096))
                    for line in reversed(h.read().decode(errors='replace').splitlines()):
                        parts = line.split(',')
                        if len(parts) >= 9 and parts[0].isdigit():
                            latest = int(parts[0]) / 1e9; break
            elapsed = meta.get('wall_seconds')
            if elapsed is None:
                elapsed = (datetime.now(timezone.utc) - datetime.fromisoformat(meta['started_utc'])).total_seconds()
            query = f'{latest:.2f}/{meta["sim_time"]:g}s' if latest is not None else 'starting'
            print(f'  {case}{seed}: {state:7} query={query:13} wall={elapsed/60:.1f}min')
print(f'Completed formal runs: {complete}/18')
