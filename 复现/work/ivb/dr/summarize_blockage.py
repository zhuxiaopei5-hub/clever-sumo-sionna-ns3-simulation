#!/usr/bin/env python3
"""Export observed NLOSv episodes; do not invent exact transitions between queries."""
import argparse
from collections import Counter
import csv
import json
from pathlib import Path

from analyze_diagnostics import Run


def summarize(run):
    intervals, links = [], []
    for pair, events in sorted(run.geometry.items()):
        counts = Counter(r['classification'] for _, r in events)
        start = last = previous = None
        blockers = set()
        episodes = 0
        for t, row in events:
            if row['classification'] == 'NLOSv':
                if start is None:
                    start, previous = t, last
                    blockers = set()
                last_nlos = t
                blockers.update(row['blockers'].split(':'))
            elif start is not None:
                intervals.append({'tx': pair[0], 'rx': pair[1], 'previous_query_ns': previous,
                    'first_nlosv_ns': start, 'last_nlosv_ns': last_nlos, 'next_clear_query_ns': t,
                    'blockers': ':'.join(sorted(blockers))})
                episodes += 1
                start = None
            last = t
        if start is not None:
            intervals.append({'tx': pair[0], 'rx': pair[1], 'previous_query_ns': previous,
                'first_nlosv_ns': start, 'last_nlosv_ns': last_nlos, 'next_clear_query_ns': None,
                'blockers': ':'.join(sorted(blockers))})
            episodes += 1
        share = counts['NLOSv'] / len(events)
        links.append({'tx': pair[0], 'rx': pair[1], 'queries': len(events),
            'nlosv_queries': counts['NLOSv'], 'nlosv_query_fraction': share,
            'nlosv_episodes': episodes, 'frequent_by_our_rule': episodes >= 2 and share >= .1})
    return intervals, links


def main():
    p = argparse.ArgumentParser(); p.add_argument('run', type=Path)
    p.add_argument('--output', type=Path, required=True); args = p.parse_args()
    intervals, links = summarize(Run(args.run))
    args.output.mkdir(parents=True, exist_ok=True)
    for name, data, fields in (
        ('blockage_intervals.csv', intervals, ['tx','rx','previous_query_ns','first_nlosv_ns','last_nlosv_ns','next_clear_query_ns','blockers']),
        ('blockage_links.csv', links, ['tx','rx','queries','nlosv_queries','nlosv_query_fraction','nlosv_episodes','frequent_by_our_rule'])):
        with (args.output / name).open('w') as f:
            w = csv.DictWriter(f, fieldnames=fields); w.writeheader(); w.writerows(data)
    summary = {'rule': 'at least 2 observed NLOSv episodes and at least 10% NLOSv queries',
        'intervals': len(intervals), 'links_with_nlosv': sum(r['nlosv_queries'] > 0 for r in links),
        'frequent_links': [r for r in links if r['frequent_by_our_rule']],
        'note': 'Query-weighted fractions, not time-weighted durations. Transition times are bounded by neighboring queries.'}
    (args.output / 'blockage_summary.json').write_text(json.dumps(summary, indent=2) + '\n')
    print(json.dumps(summary, indent=2))


if __name__ == '__main__': main()
