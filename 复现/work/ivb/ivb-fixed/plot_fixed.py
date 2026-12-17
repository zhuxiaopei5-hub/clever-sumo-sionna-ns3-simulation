#!/usr/bin/env python3
"""Standalone SINR distribution panels; preserve success/candidate populations separately."""
import argparse
import csv
import json
import math
from pathlib import Path

import matplotlib
matplotlib.use('Agg')
import matplotlib.pyplot as plt
import numpy as np

HERE=Path(__file__).resolve().parent
CASES={'A3':('A3: 3GPP, no coexistence','#2467ad'),
       'B':('B: 3GPP, coexistence','#dc7529'),
       'C':('C: ray tracing, coexistence','#25844e')}


def rows(path):
    if path.exists():
        with path.open() as f: yield from csv.DictReader(f)


def read(run,cohort):
    values={(kind,subset):[] for kind in ('rx-pooled','rx-nr','pssch') for subset in ('all','frequent')}
    nonfinite={kind:0 for kind in ('rx-pooled','rx-nr','pssch')}
    entries={r['vehicle']:int(r['time_ns']) for r in rows(run/'nodes.csv')}
    nodes={r['node']:r['vehicle'] for r in rows(run/'nodes.csv')}
    exits={r['vehicle']:int(r['time_ns']) for r in rows(run/'vehicle_exits.csv')}
    def active(v,t):return v in entries and entries[v]<=t and (v not in exits or t<exits[v])
    for r in rows(run/'rx.csv'):
        value=float(r['sinr']);rx='veh'+r['rx'];t=int(r['time'])*1000
        if not active(rx,t):continue
        for kind in ('rx-pooled',)+ (('rx-nr',) if r['technology']=='NR-V2X' else ()):
            if not math.isfinite(value):nonfinite[kind]+=1;continue
            values[kind,'all'].append(value)
            if rx in cohort:values[kind,'frequent'].append(value)
    for r in rows(run/'phy_candidates.csv'):
        if r['channel']!='PSSCH':continue
        t=int(r['tx_time_ns']);tx=nodes.get(r['tx_node']);rx=nodes.get(r['rx_node'])
        if not active(tx,t) or not active(rx,t):continue
        value=float(r['sinr_db'])
        if not math.isfinite(value):nonfinite['pssch']+=1;continue
        values['pssch','all'].append(value)
        if rx in cohort:values['pssch','frequent'].append(value)
    return values,nonfinite


def main():
    p=argparse.ArgumentParser();p.add_argument('group',type=Path);p.add_argument('--output',type=Path,required=True)
    p.add_argument('--seeds',default='1,2,3');p.add_argument('--results',type=Path,default=HERE/'results')
    args=p.parse_args();seeds=[int(s) for s in args.seeds.split(',')]
    pooled={};stats={};cohorts={}
    for case in CASES:
        accum={(kind,subset):[] for kind in ('rx-pooled','rx-nr','pssch') for subset in ('all','frequent')}
        excluded={kind:0 for kind in ('rx-pooled','rx-nr','pssch')}
        for seed in seeds:
            summary=json.loads((args.results/f'{args.group.name}-seed{seed}/summary.json').read_text())
            cohort=set(summary['frequent_receivers']);cohorts[str(seed)]=sorted(cohort)
            run=args.group/f'{case}-seed{seed}'
            if not (run/'DONE').exists():raise ValueError(f'Incomplete run: {run}')
            values,nonfinite=read(run,cohort)
            for key,v in values.items():accum[key].extend(v)
            for key,count in nonfinite.items():excluded[key]+=count
        pooled[case]={key:np.asarray(v) for key,v in accum.items()}
        stats[case]={'nonfinite_excluded':excluded,
            'sample_counts':{':'.join(key):len(v) for key,v in accum.items()}}
    panels=[('rx-pooled','Successful receptions: both technologies pooled'),
            ('rx-nr','Successful NR-V2X receptions'),('pssch','NR PSSCH candidates before SCI filtering')]
    fig,axes=plt.subplots(3,2,figsize=(12,10.8),layout='constrained',dpi=160)
    for row,(kind,title) in enumerate(panels):
        arrays=[pooled[case][kind,'all'] for case in CASES]
        all_values=np.concatenate([a for a in arrays if len(a)]) if any(len(a) for a in arrays) else np.array([])
        low=math.floor(float(all_values.min())/2)*2 if len(all_values) else -20
        high=math.ceil(float(all_values.max())/2)*2+2 if len(all_values) else 80
        bins=np.arange(low,high+2,2)
        for col,subset in enumerate(('all','frequent')):
            ax=axes[row,col];has_data=False
            for case,(label,color) in CASES.items():
                values=pooled[case][kind,subset]
                if not len(values):continue
                counts,_=np.histogram(values,bins=bins,density=True)
                ax.stairs(counts,bins,label=f'{label} (n={len(values):,})',color=color,linewidth=1.5)
                has_data=True
            ax.set_title(title+'\n'+('All active vehicles' if col==0 else 'C-selected frequent NLOSv receivers'),fontsize=10)
            ax.set_xlabel('SINR [dB]');ax.set_ylabel('Density [1/dB]');ax.grid(alpha=.2)
            ax.set_xlim(low,high)
            if has_data:ax.legend(fontsize=7.5,loc='best')
            else:
                ax.set_ylim(axes[row,0].get_ylim())
                ax.text(.5,.5,'No receivers satisfy the predefined rule',ha='center',va='center',transform=ax.transAxes)
    fig.suptitle(f'{args.group.name}: maximum 5 interactions, seeds '+','.join(map(str,seeds)),fontsize=13)
    args.output.parent.mkdir(parents=True,exist_ok=True)
    fig.savefig(args.output);fig.savefig(args.output.with_suffix('.svg'))
    args.output.with_suffix('.json').write_text(json.dumps({'group':str(args.group),'seeds':seeds,
        'cohorts_by_seed':cohorts,'statistics':stats,'histogram_bin_width_db':2,
        'note':'Raw histograms; no Gaussian fitting. Successful packets and buffered PSSCH candidates are different populations.'},indent=2)+'\n')
    print(args.output)


if __name__=='__main__':main()
