#!/usr/bin/env python3
"""Export a standalone scientific plot of matched SINR and geometric blockage."""
import argparse
import math
from pathlib import Path
import matplotlib
matplotlib.use('Agg')
import matplotlib.pyplot as plt
from analyze_diagnostics import Run

p = argparse.ArgumentParser(); p.add_argument('B', type=Path); p.add_argument('C', type=Path)
p.add_argument('--output', type=Path, required=True); args = p.parse_args()
b, c = Run(args.B), Run(args.C)
left, _ = b.candidates(); right, _ = c.candidates()
common = [k for k in left.keys() & right.keys() if right[k]['channel'] == 'PSSCH']
pair_counts = {}
for k in common:
    row = right[k]; pair = row['tx'], row['rx']
    if pair[0] == pair[1]: continue
    g = c.geom(*pair, int(row['tx_time_ns']))
    if g and g['classification'] == 'NLOSv':
        pair_counts[pair] = pair_counts.get(pair, 0) + 1
pair = max(pair_counts, key=pair_counts.get) if pair_counts else ('veh1', 'veh3')
fig, axes = plt.subplots(2, 1, figsize=(10, 7), constrained_layout=True, sharex=True)
for run, label, color in ((left, 'B: 3GPP', '#1565c0'), (right, 'C: ray tracing', '#d84315')):
    data = sorted((int(run[k]['tx_time_ns']) / 1e9, float(run[k]['sinr_db']))
                  for k in common if (run[k]['tx'], run[k]['rx']) == pair)
    if data:
        axes[0].scatter([t for t, _ in data], [s for _, s in data], s=6, alpha=.65, label=label, color=color)
axes[0].axhline(10, color='black', linewidth=.8, linestyle='--', label='10 dB criterion')
axes[0].set(xlabel='Simulation time [s]', ylabel='PSSCH SINR [dB]', title=f'Matched radio events: {pair[0]} to {pair[1]}')
axes[0].legend(loc='best'); axes[0].grid(alpha=.2)
events = c.geometry.get(pair, [])
if events:
    axes[1].step([t / 1e9 for t, _ in events],
        [1 if r['classification'] == 'NLOSv' else 0 for _, r in events], where='post', color='#37474f')
axes[1].set(xlabel='Simulation time [s]', ylabel='Vehicle blockage', yticks=[0, 1],
    yticklabels=['clear/static', 'NLOSv'], title='Direct-segment classification at channel-query instants')
axes[1].grid(alpha=.2)
args.output.parent.mkdir(parents=True, exist_ok=True)
fig.savefig(args.output, dpi=180)
print(args.output)
