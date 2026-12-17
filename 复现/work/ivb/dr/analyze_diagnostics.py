#!/usr/bin/env python3
"""Pair binary decisions conservatively; export coverage and both DR denominators."""
import argparse
from bisect import bisect_right
from collections import Counter, defaultdict
import csv
import json
import math
from pathlib import Path


def rows(path):
    if not path.exists():
        return
    with path.open() as f:
        yield from csv.DictReader(f)


def binary_stats(pairs):
    pairs = list(pairs)
    table = Counter((bool(a), bool(b)) for a, b in pairs)
    different = table[False, True] + table[True, False]
    union = sum(a or b for a, b in pairs)
    return {'matched': len(pairs), 'both_positive': table[True, True],
        'B_only_positive': table[True, False], 'C_only_positive': table[False, True],
        'both_negative': table[False, False], 'disagreements': different,
        'positive_union': union,
        'dr_all_matched': different / len(pairs) if pairs else None,
        'dr_positive_union': different / union if union else None}


def unique_index(data, key, outcome, label):
    index, repeated, raw_count = {}, Counter(), 0
    for row in data:
        raw_count += 1
        k = key(row)
        if k in index:
            if outcome(index[k]) != outcome(row):
                raise ValueError(f'{label}: duplicate event key with conflicting decisions: {k}')
            repeated[k] += 1
        else:
            index[k] = row
    return index, {'raw_rows': raw_count, 'unique_events': len(index),
        'duplicate_rows': raw_count - len(index), 'duplicate_groups': len(repeated)}


def match_coverage(left, right, category_field):
    """Report each direction/channel so a large group cannot hide poor matching."""
    common = left.keys() & right.keys()
    def counts(nleft, nright, ncommon):
        return {'B_events': nleft, 'C_events': nright, 'matched': ncommon,
            'B_unmatched': nleft - ncommon, 'C_unmatched': nright - ncommon,
            'B_match_fraction': ncommon / nleft if nleft else None,
            'C_match_fraction': ncommon / nright if nright else None}
    result = counts(len(left), len(right), len(common))
    lc = Counter(r[category_field] for r in left.values())
    rc = Counter(r[category_field] for r in right.values())
    mc = Counter(right[k][category_field] for k in common)
    result['by_category'] = {category: counts(lc[category], rc[category], mc[category])
        for category in sorted(lc.keys() | rc.keys())}
    return result


class Run:
    def __init__(self, directory):
        self.path = Path(directory)
        if not (self.path / 'DONE').exists():
            raise ValueError(f'Run is not complete: {self.path}')
        self.meta = json.loads((self.path / 'metadata.json').read_text())
        self.nodes = list(rows(self.path / 'nodes.csv'))
        self.by_vehicle = {r['vehicle']: r for r in self.nodes}
        self.by_node = {r['node']: r for r in self.nodes}
        self.geometry = defaultdict(list)
        grouped = defaultdict(dict)
        for r in rows(self.path / 'sionna_geometry.csv'):
            grouped[r['tx'], r['rx']][int(r['time_ns'])] = r
        for key, items in grouped.items():
            self.geometry[key] = sorted(items.items())
        self.geom_times = {k: [t for t, _ in v] for k, v in self.geometry.items()}
        self.path_audit = {}
        for r in rows(self.path / 'pathloss_audit.csv'):
            self.path_audit[r['tx'], r['rx'], int(r['time_ns'])] = r

    def active(self, tx, rx, t):
        return all(v in self.by_vehicle and int(self.by_vehicle[v]['time_ns']) <= t for v in (tx, rx))

    def vehicle(self, node):
        return self.by_node.get(str(node), {}).get('vehicle')

    def geom(self, tx, rx, t):
        entries = self.geometry.get((tx, rx), [])
        if not entries:
            return None
        index = bisect_right(self.geom_times[tx, rx], t) - 1
        # Query must be at the actual transmit time; no carrying a stale label forward.
        if index < 0 or entries[index][0] != t:
            return None
        return entries[index][1]

    def frequent_links(self):
        result = set()
        for pair, events in self.geometry.items():
            previous, episodes, nlosv = False, 0, 0
            for _, row in events:
                blocked = row['classification'] == 'NLOSv'
                episodes += blocked and not previous
                nlosv += blocked
                previous = blocked
            if episodes >= 2 and nlosv / len(events) >= .1:
                result.add(pair)
        return result

    def valid_paths(self, tx, rx, t):
        audit = self.path_audit.get((tx, rx, t))
        if audit is None or audit.get('audit_version') != '2':
            return None
        return int(audit['valid_path_count']) > 0 and audit.get('placeholder_300db') != '1'

    def interference(self):
        inactive = 0
        def active_rows():
            nonlocal inactive
            for r in rows(self.path / 'interference.csv'):
                if self.active(r['tx'], r['rx'], int(r['time_ns'])):
                    yield r
                else:
                    inactive += 1
        index, counts = unique_index(active_rows(),
            lambda r: tuple(r[k] for k in ('time_ns', 'direction', 'tx', 'rx', 'duration_ns', 'spectrum')),
            lambda r: r['included'], 'interference')
        counts['inactive_rows_excluded'] = inactive
        return index, counts

    def candidates(self):
        inactive = 0
        def active_rows():
            nonlocal inactive
            for r in rows(self.path / 'phy_candidates.csv'):
                if r['tagged'] != '1':
                    raise ValueError('Untagged PHY candidate: cannot establish transmit identity')
                r = dict(r, tx=self.vehicle(r['tx_node']), rx=self.vehicle(r['rx_node']))
                if self.active(r['tx'], r['rx'], int(r['tx_time_ns'])):
                    yield r
                else:
                    inactive += 1
        index, counts = unique_index(active_rows(),
            lambda r: tuple(r[k] for k in ('tx_time_ns', 'channel', 'tx', 'rx', 'rb')),
            lambda r: r['sinr_ge_10db'], 'PHY candidates')
        if counts['duplicate_rows']:
            raise ValueError('Repeated PHY event key: refusing to merge distinct receive attempts')
        counts['inactive_rows_excluded'] = inactive
        return index, counts

    def actual_outcomes(self, candidates):
        decisions = list(rows(self.path / 'phy_decisions.csv'))
        rnti_node = {}
        for r in decisions:
            if r['rx_rnti'] in rnti_node and rnti_node[r['rx_rnti']] != r['rx_node']:
                raise ValueError('RNTI reassignment detected; need time-dependent mapping')
            rnti_node[r['rx_rnti']] = r['rx_node']
        idx = defaultdict(list)
        for r in decisions:
            tx = rnti_node.get(r['tx_rnti'])
            k = (r['time_ns'], r['channel'], tx, r['rx_node'], r['rb_start'], r['rb_end'])
            idx[k].append(r)
        skipped = {}
        for r in rows(self.path / 'phy_skips.csv'):
            skipped[tuple(r[k] for k in ('time_ns', 'tx_time_ns', 'tx_node', 'rx_node', 'payload_hash'))] = r['reason']
        result, coverage = {}, Counter()
        for key, r in candidates.items():
            rb = [int(x) for x in r['rb'].split(':') if x]
            k = (r['time_ns'], r['channel'], r['tx_node'], r['rx_node'], str(min(rb)), str(max(rb)))
            matches = idx.get(k, [])
            if len(matches) > 1:
                raise ValueError(f'Ambiguous PHY decision join: {k}')
            if matches:
                decision = matches[0]
                result[key] = decision['corrupt'] == '0'
                coverage['decoded_ok' if result[key] else 'decoded_corrupt'] += 1
            elif r['channel'] == 'PSSCH' and (skip_key := tuple(r[k] for k in (
                    'time_ns', 'tx_time_ns', 'tx_node', 'rx_node', 'payload_hash'))) in skipped:
                reason = skipped[skip_key]
                coverage[reason] += 1
                if reason == 'no_expected_tb':
                    result[key] = False
            else:
                coverage['no_outcome_record'] += 1
        return result, dict(coverage)


def compare(b, c):
    for name in ('seed', 'sim_time', 'depth', 'scene_sha256', 'binary_sha256', 'sumo_version', 'patch_manifest'):
        if b.meta.get(name) != c.meta.get(name):
            raise ValueError(f'Incompatible runs: {name}')
    output = {'B': str(b.path), 'C': str(c.path), 'seed': b.meta['seed'],
        'sim_time': b.meta['sim_time'], 'metrics': [], 'coverage': {}}
    frequent_links = c.frequent_links()
    output['frequent_link_rule'] = 'at least 2 observed NLOSv episodes and at least 10% NLOSv queries in C'
    output['frequent_links'] = sorted(frequent_links)
    for kind, method, decision in (
        ('interferer_detection', 'interference', lambda r: r['included'] == '1'),
        ('sinr_decodability', 'candidates', lambda r: r['sinr_ge_10db'] == '1')):
        left, lc = getattr(b, method)()
        right, rc = getattr(c, method)()
        common = left.keys() & right.keys()
        output['coverage'][kind] = dict(B=lc, C=rc, **match_coverage(left, right,
            'direction' if method == 'interference' else 'channel'))
        if method == 'candidates':
            output['coverage'][kind]['same_payload_hash'] = sum(left[k]['payload_hash'] == right[k]['payload_hash'] for k in common)
            output['coverage'][kind]['different_payload_hash'] = sum(left[k]['payload_hash'] != right[k]['payload_hash'] for k in common)
        categories = sorted({r['direction'] if method == 'interference' else r['channel']
                             for r in left.values()} | {r['direction'] if method == 'interference' else r['channel']
                             for r in right.values()})
        for category in categories:
            subsets = ['all', 'NLOSv', 'frequent_links']
            if c.path_audit:
                subsets += ['valid_paths', 'NLOSv_valid_paths']
            for subset in subsets:
                selected = []
                geom_count = 0
                for k in common:
                    r = right[k]
                    if r.get('direction', r.get('channel')) != category:
                        continue
                    t = int(r.get('tx_time_ns', r.get('time_ns')))
                    g = c.geom(r['tx'], r['rx'], t)
                    geom_count += g is not None
                    if (subset == 'all' or
                        (subset == 'NLOSv' and g is not None and g['classification'] == 'NLOSv') or
                        (subset == 'frequent_links' and (r['tx'], r['rx']) in frequent_links) or
                        (subset == 'valid_paths' and c.valid_paths(r['tx'], r['rx'], t) is True) or
                        (subset == 'NLOSv_valid_paths' and g is not None and g['classification'] == 'NLOSv'
                         and c.valid_paths(r['tx'], r['rx'], t) is True)):
                        selected.append(k)
                stats = binary_stats((decision(left[k]), decision(right[k])) for k in selected)
                output['metrics'].append(dict(metric=kind, category=category, subset=subset,
                    geometry_matched=geom_count, **stats))
        if method == 'candidates':
            lo, lcoverage = b.actual_outcomes(left)
            ro, rcoverage = c.actual_outcomes(right)
            output['coverage']['actual_decoding'] = {'B': lcoverage, 'C': rcoverage}
            for category in categories:
                selected = [k for k in common if k in lo and k in ro and right[k]['channel'] == category
                            and left[k]['payload_hash'] == right[k]['payload_hash']]
                output['metrics'].append(dict(metric='actual_decoding', category=category,
                    subset='all', **binary_stats((lo[k], ro[k]) for k in selected)))
                payload_keys = [k for k in common if right[k]['channel'] == category
                                and left[k]['payload_hash'] == right[k]['payload_hash']]
                output['metrics'].append(dict(metric='sinr_decodability_same_payload', category=category,
                    subset='all', **binary_stats((decision(left[k]), decision(right[k])) for k in payload_keys)))
    output['geometry'] = dict(Counter(r['classification'] for values in c.geometry.values() for _, r in values))
    output['pathloss_audit'] = {}
    for name, run in (('B', b), ('C', c)):
        audit = list(run.path_audit.values())
        verified = [r for r in audit if r.get('audit_version') == '2']
        output['pathloss_audit'][name] = {
            'unique_queries': len(audit),
            'legacy_queries_not_counted': len(audit) - len(verified),
            'no_valid_paths': sum(r['no_valid_paths'] == '1' for r in verified),
            'placeholder_300db': sum(r.get('placeholder_300db') == '1' for r in verified),
            'nlosv_queries': sum(r['classification'] == 'NLOSv' for r in verified),
            'nlosv_no_valid_paths': sum(r['classification'] == 'NLOSv' and r['no_valid_paths'] == '1' for r in verified)}
    return output


def percent(value):
    return 'N/A' if value is None else f'{value:.2%}'


def main():
    p = argparse.ArgumentParser()
    p.add_argument('B', type=Path); p.add_argument('C', type=Path)
    p.add_argument('--output', type=Path, required=True)
    args = p.parse_args()
    data = compare(Run(args.B), Run(args.C))
    args.output.mkdir(parents=True, exist_ok=True)
    (args.output / 'summary.json').write_text(json.dumps(data, indent=2, ensure_ascii=False) + '\n')
    fields = sorted(set().union(*(r.keys() for r in data['metrics'])))
    with (args.output / 'metrics.csv').open('w') as f:
        w = csv.DictWriter(f, fieldnames=fields); w.writeheader(); w.writerows(data['metrics'])
    lines = ['# B/C 补充诊断结果', '',
        f"种子 {data['seed']}，仿真 {data['sim_time']} 秒。", '',
        '仅比较两个运行中严格匹配的、已进入场景的事件。未匹配事件单独报告，不能当成判断不一致。',
        'SINR 比较要求发送时刻、收发车辆、信道和资源块一致；报文指纹完全相同的子集另列。实际解码 DR 仅比较指纹相同的子集。', '',
        '|指标|方向/信道|子集|匹配事件|不一致数|不一致数/全部匹配|不一致数/正判断并集|',
        '|---|---|---|---:|---:|---:|---:|']
    for r in data['metrics']:
        lines.append(f"|{r['metric']}|{r['category']}|{r['subset']}|{r['matched']}|{r['disagreements']}|"
                     f"{percent(r['dr_all_matched'])}|{percent(r['dr_positive_union'])}|")
    lines += ['', '## 事件覆盖', '', '```json', json.dumps(data['coverage'], indent=2, ensure_ascii=False),
        '```', '', '## 射线审计', '', '```json', json.dumps(data['pathloss_audit'], indent=2), '```', '',
        '路径数量及有效路径子集仅采用audit_version=2。早期辅助记录的外层数组数量不作为路径数；legacy_queries_not_counted单列，不参与有效路径分组。', '',
        '## 几何查询分类', '', '```json', json.dumps(data['geometry'], indent=2), '```', '',
        'NR 的 SINR 判据是 10 dB，来自论文表 III。实际解码结果另列，包含错误模型和控制信息影响。',
        '物理层统计的总体是已进入 NR 接收缓冲的候选信号；在信道传播过滤或半双工阶段未进入该缓冲的信号不自动判为解码失败。',
        'NLOSv 表示本次查询的直达线段被其他车辆网格遮挡，且未被静态网格遮挡；几何分类使用服务端缓存的实际网格状态。',
        'NLOSv 子集是发生遮挡的事件子集，不等于论文未公开筛选细节的“频繁 NLOSv 车辆集合”。',
        'frequent_links 使用本文自定规则：C 组中至少两段 NLOSv 观测，且至少 10% 的该有向链路查询为 NLOSv；该子集包含这些链路的全部匹配事件。',
        '独立350 dB观测版本另有有效路径审计；上游无有效路径时返回300 dB占位损耗。有效路径数为0仅反映本次采样与求解，不能证明真实传播不存在。valid_paths 子集排除这些无路径查询。',
        '两种 DR 分母均保留，以明确统计口径；不能仅靠得到接近论文的百分数判定复现成功。', '']
    (args.output / '结果.md').write_text('\n'.join(lines))
    print(json.dumps(data['coverage'], indent=2))


if __name__ == '__main__':
    main()
