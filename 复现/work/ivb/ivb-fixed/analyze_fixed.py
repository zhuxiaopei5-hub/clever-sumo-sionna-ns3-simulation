#!/usr/bin/env python3
"""Audit physical dispatch and pair Wi-Fi messages independently of CSMA send jitter."""
import argparse
from collections import Counter, defaultdict
import csv
import json
from pathlib import Path

from analyze_diagnostics import Run, binary_stats, compare, percent, rows, interference_rows


def physical_audit(run, configured=None):
    dispatch = {}
    untracked = 0
    for r in rows(run.path / 'dispatch.csv'):
        tx = run.vehicle(r['tx_node'])
        if tx is None:
            untracked += 1
            continue
        key = r['direction'], tx, r['physical_id']
        if key in dispatch:
            raise ValueError(f'Duplicate physical dispatch: {key}')
        dispatch[key] = r
    received = defaultdict(set)
    multiplicity = Counter()
    source_roles = defaultdict(set)
    count = Counter()
    for r in interference_rows(run):
        key = r['direction'], r['tx'], r['physical_id']
        if r['physical_id'] == '0' or key not in dispatch:
            raise ValueError(f'Candidate without a physical dispatch: {key}')
        call = dispatch[key]
        if any(r[field] != call[field] for field in ('time_ns', 'duration_ns', 'message_id', 'message_attempt')):
            raise ValueError(f'Candidate and physical dispatch disagree: {key}')
        identity = (*key, r['rx'])
        multiplicity[identity] += 1
        if multiplicity[identity] > 1:
            raise ValueError(f'Repeated cross-RAT injection: {identity}')
        received[key].add(r['rx'])
        count[r['direction']] += 1
        source_roles[r['direction']].add(r['rx'])
    configured = configured or run.meta.get('configured_vehicles')
    independent_population = configured is not None
    for key in dispatch:
        direction = key[0]
        expected_tech = 'NR-V2X' if direction == 'DSRC-to-NR' else 'DSRC'
        expected = ({v for v, tech in configured.items() if tech == expected_tech}
                    if configured else source_roles[direction])
        if received[key] != expected:
            raise ValueError(f'Missing/extra cross-RAT receiver for {key}: '
                f'expected {sorted(expected)}, got {sorted(received[key])}')
    return {'physical_transmissions': len(dispatch), 'untracked_transmissions': untracked,
        'candidate_rows_by_direction': dict(count), 'duplicate_injections': 0,
        'receiver_population_from_inputs': independent_population,
        'tracker_slot_to_actual_vehicle': getattr(run, 'tracker_vehicle_labels', {}),
        'max_copies_per_transmission_receiver': max(multiplicity.values(), default=0)}


def semantic_index(run):
    index = {}
    totals = Counter()
    # Physical identity is used here; no statistical merging can hide repeated injections.
    physical = set()
    for r in interference_rows(run):
        if r['direction'] != 'DSRC-to-NR' or not run.active(r['tx'], r['rx'], int(r['time_ns'])):
            continue
        identity = r['tx'], r['rx'], r['physical_id']
        if identity in physical:
            raise ValueError(f'Repeated physical candidate: {identity}')
        physical.add(identity)
        totals['active_candidates'] += 1
        if not r['message_id']:
            totals['untagged_candidates'] += 1
            continue
        key = r['tx'], r['rx'], r['message_id'], r['message_attempt']
        if key in index:
            raise ValueError(f'Ambiguous logical message/attempt: {key}')
        index[key] = r
        totals['tagged_candidates'] += 1
    return index, dict(totals)


def timing_stats(values):
    values = sorted(values)
    if not values:
        return {'count': 0, 'median_abs_ns': None, 'p95_abs_ns': None, 'max_abs_ns': None}
    return {'count': len(values), 'median_abs_ns': values[(len(values) - 1) // 2],
        'p95_abs_ns': values[int((len(values) - 1) * .95)], 'max_abs_ns': values[-1]}


def semantic_compare(b, c):
    left, lc = semantic_index(b)
    right, rc = semantic_index(c)
    common = left.keys() & right.keys()
    coverage = {'B': lc, 'C': rc, 'matched': len(common),
        'B_unmatched_tagged': len(left) - len(common), 'C_unmatched_tagged': len(right) - len(common)}
    for case, counts, index in (('B', lc, left), ('C', rc, right)):
        coverage[case + '_all_candidate_match_fraction'] = (len(common) / counts['active_candidates']
            if counts.get('active_candidates') else None)
        coverage[case + '_tagged_match_fraction'] = len(common) / len(index) if index else None
    coverage['same_psdu_hash'] = sum(left[k]['payload_hash'] == right[k]['payload_hash'] for k in common)
    coverage['same_duration'] = sum(left[k]['duration_ns'] == right[k]['duration_ns'] for k in common)
    coverage['exact_time'] = sum(left[k]['time_ns'] == right[k]['time_ns'] for k in common)
    for case,run,index in (('B',b,left),('C',c,right)):
        coverage[case+'_geometry_matched'] = sum(run.geom(index[k]['tx'],index[k]['rx'],
            int(index[k]['time_ns'])) is not None for k in common)
    message_hashes = []
    for run in (b, c):
        hashes = {}
        for row in rows(run.path / 'generated_messages.csv'):
            if row['message_id'] in hashes:
                raise ValueError(f'Duplicate application message identity: {row["message_id"]}')
            hashes[row['message_id']] = row['application_hash']
        message_hashes.append(hashes)
    def same_application(k):
        names = right[k]['message_id'].split(';')
        return all(name in message_hashes[0] and name in message_hashes[1] and
            message_hashes[0][name] == message_hashes[1][name] for name in names)
    coverage['application_hashes_collected'] = all(message_hashes)
    coverage['same_application_payload'] = sum(same_application(k) for k in common)
    timing = timing_stats([abs(int(left[k]['time_ns']) - int(right[k]['time_ns'])) for k in common])
    frequent = c.frequent_links()
    frequent_receivers = c.frequent_receivers()
    stats = []
    for subset in ('all', 'NLOSv', 'frequent_links', 'frequent_receivers', 'same_application_payload', 'same_psdu'):
        selected = []
        for k in common:
            r = right[k]
            g = c.geom(r['tx'], r['rx'], int(r['time_ns']))
            if (subset == 'all' or
                subset == 'NLOSv' and g is not None and g['classification'] == 'NLOSv' or
                subset == 'frequent_links' and (r['tx'], r['rx']) in frequent or
                subset == 'frequent_receivers' and r['rx'] in frequent_receivers or
                subset == 'same_application_payload' and same_application(k) or
                subset == 'same_psdu' and left[k]['payload_hash'] == r['payload_hash']):
                selected.append(k)
        stats.append(dict(subset=subset, **binary_stats(
            (left[k]['included'] == '1', right[k]['included'] == '1') for k in selected)))
    by_message = {}
    for kind, label in (('1', 'CAM'), ('2', 'CPM')):
        l = {k for k, r in left.items() if all(m.split(':')[1] == kind for m in r['message_id'].split(';'))}
        r = {k for k, row in right.items() if all(m.split(':')[1] == kind for m in row['message_id'].split(';'))}
        matched = l & r
        by_message[label] = {'B': len(l), 'C': len(r), 'matched': len(matched),
            'B_fraction': len(matched) / len(l) if l else None,
            'C_fraction': len(matched) / len(r) if r else None}
    return {'identity': 'transmitter, receiver, station/message-kind/generation-ns, physical attempt ordinal',
        'coverage': coverage, 'timing': timing, 'by_message': by_message, 'metrics': stats,
        'interpretation': 'Same logical messages at their own realized send times; this is not a fixed-time counterfactual propagation comparison.'}


def analyze(left, right):
    b, c = Run(left), Run(right)
    for field in ('runtime_libraries_sha256', 'base_patch_manifest', 'experiment_revision',
                  'common_frequency_hz', 'scene_assets_sha256', 'sumo_inputs_sha256',
                  'position_threshold_m', 'project_configs_sha256',
                  'configured_vehicles', 'diagnostic_scripts_sha256'):
        if b.meta.get(field) != c.meta.get(field):
            raise ValueError(f'Incompatible revised runs: {field}')
    data = compare(b, c)
    data['physical_dispatch_audit'] = {'B': physical_audit(b), 'C': physical_audit(c)}
    data['semantic_interference'] = semantic_compare(b, c)
    return data


def main():
    p = argparse.ArgumentParser(); p.add_argument('B', type=Path); p.add_argument('C', type=Path)
    p.add_argument('--output', type=Path, required=True); args = p.parse_args()
    data = analyze(args.B, args.C)
    args.output.mkdir(parents=True, exist_ok=True)
    (args.output / 'summary.json').write_text(json.dumps(data, indent=2, ensure_ascii=False) + '\n')
    fields = sorted(set().union(*(r.keys() for r in data['metrics'])))
    with (args.output / 'strict-metrics.csv').open('w') as f:
        writer = csv.DictWriter(f, fieldnames=fields); writer.writeheader(); writer.writerows(data['metrics'])
    semantic = data['semantic_interference']; coverage = semantic['coverage']
    lines = ['# 修正版 B/C 配对结果', '', f"种子{data['seed']}，{data['sim_time']}秒。", '',
        '物理派发审计通过：每次发送对每个跨技术接收机只登记一次。', '',
        '## DSRC→NR 消息匹配', '',
        '按消息生成标识配对，保留各自真实发送时刻。该统计包含接入时序的变化，不视为固定时刻的纯传播模型对照。', '',
        f"全部活跃候选的匹配率：B {percent(coverage['B_all_candidate_match_fraction'])}，C {percent(coverage['C_all_candidate_match_fraction'])}。", '',
        '|子集|匹配数|不一致数|DR_all|DR_union|', '|---|---:|---:|---:|---:|']
    for r in semantic['metrics']:
        lines.append(f"|{r['subset']}|{r['matched']}|{r['disagreements']}|{percent(r['dr_all_matched'])}|{percent(r['dr_positive_union'])}|")
    lines += ['', '```json', json.dumps({'coverage': coverage, 'timing': semantic['timing'],
        'by_message': semantic['by_message']}, indent=2), '```', '',
        '## 严格发送时刻匹配', '', '|指标|方向/信道|子集|匹配数|DR_all|DR_union|',
        '|---|---|---|---:|---:|---:|']
    for r in data['metrics']:
        lines.append(f"|{r['metric']}|{r['category']}|{r['subset']}|{r['matched']}|{percent(r['dr_all_matched'])}|{percent(r['dr_positive_union'])}|")
    lines += ['', '## 覆盖与物理派发审计', '', '```json',
        json.dumps({'coverage': data['coverage'], 'physical_dispatch_audit': data['physical_dispatch_audit'],
                    'pathloss_audit': data['pathloss_audit']}, indent=2), '```', '']
    (args.output / '结果.md').write_text('\n'.join(lines))
    print(json.dumps({'physical_audit': data['physical_dispatch_audit'], 'semantic': coverage}, ensure_ascii=False))


if __name__ == '__main__': main()
