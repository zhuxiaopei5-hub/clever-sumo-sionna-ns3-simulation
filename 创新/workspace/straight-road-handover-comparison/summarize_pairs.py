"""Compare unique application delivery at the common deadline."""
import csv
import json
import argparse
from collections import defaultdict
from pathlib import Path
from statistics import mean

root = Path(__file__).resolve().parent
parser = argparse.ArgumentParser(description=__doc__)
parser.add_argument('--results-dir',type=Path,default=root/'results')
parser.add_argument('--output',type=Path,default=root/'paired-results.csv')
options=parser.parse_args()
rows = []
baseline = None
for run in range(1, 6):
    for policy in ('dynamic', 'fixed'):
        folder = options.results_dir/f'run-{run}'/policy
        manifest = json.loads((folder/'run-manifest.json').read_text())
        result = json.loads((folder/'run-summary.json').read_text())
        counts = result['counts']
        common = (manifest['binary_sha256'], manifest['input_config'],
                  [arg for arg in manifest['command'] if not arg.startswith(('--run=', '--fixedWifi1=', '--output='))])
        if baseline is None:
            baseline = common
        assert baseline == common and manifest['returncode'] == 0 and result['run'] == run
        assert result['app_stop_s'] == 22.5 and counts['object_frames'] == 65536
        assert f'--fixedWifi1={int(policy == "fixed")}' in manifest['command']
        senders = set()
        received = set()
        first = done = None
        with (folder/'packets.csv').open() as source:
            for event in csv.DictReader(source):
                if event['event'] == 'WIFI_TX':
                    senders.add(int(event['src']) - 1)
                    if first is None:
                        first = float(event['time_s'])
                elif event['event'] == 'WIFI_RX':
                    received.add(int(event['seq']))
                elif event['event'] == 'OBJECT_COMPLETE':
                    done = float(event['time_s'])
        unique = counts['unique_frames']
        assert len(received) + counts.get('fec_recovered', 0) == unique
        assert bool(done) == bool(counts.get('object_complete',0))
        switches = counts.get('HANDOVER',0)
        if policy == 'fixed':
            assert switches == 0 and senders == {1}
        else:
            assert switches > 0 and 1 in senders
        rows.append(dict(run=run, policy=policy, first_tx_s=first, deadline_s=22.5,
                         complete_s=done, senders=' '.join(map(str, sorted(senders))), switches=switches,
                         delivered=unique, total=65536, delivered_pct=unique/65536*100,
                         goodput_mbps=unique*2176*8/((done or 22.5)-first)/1e6))
with options.output.open('w') as f:
    writer=csv.DictWriter(f, fieldnames=list(rows[0])); writer.writeheader(); writer.writerows(rows)
for policy in ('dynamic','fixed'):
    sub=[r for r in rows if r['policy']==policy]
    print(policy,{k:mean(r[k] for r in sub) for k in ('delivered','delivered_pct','goodput_mbps','switches')},[r['switches'] for r in sub])
