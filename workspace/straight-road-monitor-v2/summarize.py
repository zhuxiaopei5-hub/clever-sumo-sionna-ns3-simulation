"""Validate transfer accounting and compare complete field rows to model events."""
import csv,json,statistics,sys,argparse
from pathlib import Path
h=Path(__file__).resolve().parent
parser=argparse.ArgumentParser(description=__doc__)
parser.add_argument('--runs-dir',type=Path,default=h/'validated')
parser.add_argument('--output',type=Path,default=h/'results.json')
a=parser.parse_args()
cal=json.loads((h/'calibration.json').read_text())
runs={}
for d in sorted(a.runs_dir.iterdir()):
    with (d/'packets.csv').open() as f:
        rx=set();tx=set();first=done=confirm=None;tails=[];source_rx=[];wait=[];phases=[];diag=[];first_block_release=[]
        for r in csv.DictReader(f):
            e=r['event'];t=float(r['time_s']);seq=int(r['seq']);base=int(r['chunk']);kind=int(r['kind'])
            if e=='WIFI_TX':
                if first is None:first=t
                tx.add(seq)
            if e in ('WIFI_DUP','WIFI_RX'):
                rx.add(seq)
                if base==0:source_rx.append(t)
            if e=='TAIL_RX' and base==0:tails.append(t)
            if e=='NIC_RELEASE':
                wait.append(float(r['latency_ms']))
                if base==0:first_block_release.append(t)
            if e=='OBJECT_COMPLETE':done=t
            if e=='COMPLETE_CONFIRMED' and confirm is None:confirm=t
            if e=='DIAGNOSTIC_DROP':diag.append(seq)
    c=json.loads((d/'run-summary.json').read_text())['counts']
    assert len(rx)+c.get('fec_recovered',0)>=c['unique_frames']
    if d.name!='long-contact':assert c['unique_frames']==2560 and done and confirm>=done
    if d.name=='fec-check':assert diag==[7] and c['fec_recovered']>0
    if d.name=='repair-check':assert diag==[7] and c['repair_frame_attempts']>0 and 7 in rx
    if d.name=='short-queue':assert c['peak_queue']<=32 and c['queue_backpressure']>0
    stop=done if done else 22.5
    runs[d.name]=dict(unique=c['unique_frames'],total=c['object_frames'],complete_s=done,rsu_confirm_s=confirm,first_s=first,transfer_s=stop-first,goodput_mbps=c['unique_frames']*2176*8/(stop-first)/1e6,first_block_interval_ms=1000*(max(tails)-min(source_rx)) if tails else None,mean_submit_release_ms=statistics.mean(wait),source_air_losses=len(tx-rx) if not diag else None,repairs=c.get('repair_frame_attempts',0),fec=c.get('fec_recovered',0),changes=c.get('HANDOVER',0),queue_peak=c['peak_queue'],queue_backpressure=c.get('queue_backpressure',0))
a.output.write_text(json.dumps(runs,indent=2));print(json.dumps(runs,indent=2))
