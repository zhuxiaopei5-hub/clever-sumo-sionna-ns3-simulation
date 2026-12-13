"""Extract complete rows from partial field archives, and hold out session 8."""
import csv, gzip, json, statistics, zlib, sys
from pathlib import Path
root=Path(sys.argv[1])
rows=[]
for session in (5,7,8):
    folder=root/'monitor_exp/results'/f'pulled_e2e_switch_static_test{session}'/'pi26-8'
    file=next(folder.glob('*airtime.csv.gz'))
    dec=zlib.decompressobj(31)
    raw=dec.decompress(file.read_bytes())
    lines=raw[:raw.rfind(b'\n')].decode().splitlines()
    for r in csv.DictReader(lines):
        if r['source_frames']=='600' and r['total_frames']=='684' and r['rate_flag']=='0x0011d407' and int(r['source_bytes'])==600*2176:
            rows.append(dict(session=session,archive_complete=dec.eof,file=str(file),prep_ms=float(r['request_to_send_chunk_start_ms']),submit_us=float(r['send_duration_ms'])*1000/684))
train=[r for r in rows if r['session']!=8]
test=[r for r in rows if r['session']==8]
assert len(train)==4 and len(test)==2
params={k:statistics.median(r[k] for r in train) for k in ('prep_ms','submit_us')}
out=Path(__file__).parent
rx=[]
for session in (5,7,8):
    file=next((root/'monitor_exp/results'/f'pulled_e2e_switch_static_test{session}'/'pi26-7').glob('*chunk.csv.gz'))
    raw=zlib.decompressobj(31).decompress(file.read_bytes())
    for r in csv.DictReader(raw[:raw.rfind(b'\n')].decode().splitlines()):
        if (r['node_id'],r['k'],r['p'],r['frame_payload_bytes'],r['completed'])!=('1','600','82','2176','true') or not r['decode_duration_ms']:continue
        if not r['inter_frame_mean_us'] or not r['first_to_last_frame_ms']:continue
        rx.append(dict(session=session,file=str(file),chunk=r['chunk_id'],service_us=float(r['inter_frame_mean_us']),decode_ms=float(r['decode_duration_ms']),first_last_ms=float(r['first_to_last_frame_ms']),loss=float(r['loss_rate'])))
rxtrain=[r for r in rx if r['session']!=8];rxtest=[r for r in rx if r['session']==8]
assert rxtrain and rxtest
params.update({k:statistics.median(r[k] for r in rxtrain) for k in ('service_us','decode_ms')})
params['decode_ms']=statistics.median(r['decode_ms'] for r in rxtrain if r['loss']==0)
params['recovery_ms']=statistics.median(r['decode_ms'] for r in rxtrain if r['loss']>0)
(out/'calibration.json').write_text(json.dumps(dict(profile=params,training=train,holdout=test,rx_training=rxtrain,rx_holdout=rxtest,assumptions='effective service from within-receiver inter-arrival; overlap MAC service; proportional decode cost for partial final block'),indent=2))
(out/'calibration.h').write_text('constexpr double prepMs=%(prep_ms).9f,submitUs=%(submit_us).9f,serviceUs=%(service_us).9f,decodeMs=%(decode_ms).9f,recoveryMs=%(recovery_ms).9f;\n'%params)
