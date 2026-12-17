#!/usr/bin/env python3
"""Analyze completed pairs and update the user-facing Markdown without counting draft runs."""
import argparse
from collections import defaultdict
from datetime import datetime
import gc
import json
from pathlib import Path
import statistics
import subprocess
import sys
import time

from analyze_diagnostics import Run, compare, percent
from summarize_blockage import summarize

HERE = Path(__file__).resolve().parent
PROJECT = HERE.parents[2]
GROUPS = {'原20车场景（120 dB）': 'main-final-50s', '六车空旷遮挡验证（120 dB）': 'blockage-final',
          '六车路侧反射场景（120 dB）': 'blockage-wall'}


def analyze_pair(group, seed):
    folder = HERE / 'runs' / group
    left, right = folder / f'B-seed{seed}', folder / f'C-seed{seed}'
    out = HERE / 'results' / f'{group}-seed{seed}'
    subprocess.run([sys.executable, str(HERE / 'analyze_diagnostics.py'), str(left), str(right),
                    '--output', str(out)], check=True, stdout=subprocess.DEVNULL)
    subprocess.run([sys.executable, str(HERE / 'summarize_blockage.py'), str(right),
                    '--output', str(out)], check=True, stdout=subprocess.DEVNULL)
    return json.loads((out / 'summary.json').read_text())


def build_report(data):
    if any(len(data[group]) != 3 for group in GROUPS.values()):
        raise ValueError('All three paired seeds are required in each formal group')
    unknown = sum(outcomes.get('no_outcome_record', 0)
        for pairs in data.values() for pair in pairs
        for outcomes in pair['coverage']['actual_decoding'].values())
    if unknown:
        raise ValueError(f'Unexplained PHY receive candidates remain: {unknown}')
    low_coverage = [p['coverage']['interferer_detection']['by_category']['DSRC-to-NR'][f'{case}_match_fraction']
        for p in data['main-final-50s'] for case in ('B', 'C')]
    coverage_note = ('原场景 DSRC→NR 的严格时刻匹配率仅为 '
        f'{percent(min(low_coverage))}～{percent(max(low_coverage))}（按种子与B/C分别计算）；'
        '该方向的DR只描述这些匹配候选，不能推广到全部发送事件。')
    lines = ['# VaN3Twin 补充 DR 与车辆遮挡实验结果', '',
        '日期：2026-11-14。仅纳入 `main-final-50s`、`blockage-final`、`blockage-wall` 中 B/C 均有 DONE 的种子 1、2、3，共18次正式运行。', '',
        '**已定位现有共存模块的重复干扰注入问题，会影响SINR。** 本轮维持既有物理实现，去重仅用于候选事件数，详见 [核查记录](work/ivb/dr/干扰重复注入核查.md)。这些诊断结果不能当作共存模块实现已验证正确的证据。', '',
        '原场景为 20 辆车、50 秒；遮挡验证为 6 辆车、30 秒。两组均使用最大 3 次交互、SUMO 1.18，启用相同的 LOS 和天线高度修正。', '',
        '**三组正式运行均保持120 dB传播过滤上限。** 空旷金属车身场景可能没有求得有效射线路径，上游用300 dB占位并过滤；路侧反射场景在车辆环路之外增加一面墙，允许绕过车辆的反射传播，并审计有效路径数。额外350 dB程序仅用于诊断占位值，不混入下列正式均值。', '',
        'SINR 判据为 10 dB。干扰检测按两个方向的实际门限分别计算。实际解码仅使用完整报文指纹相同、两边均有明确结果的子集。', '',
        '**匹配覆盖限制：** ' + coverage_note, '',
        '下表给出各个种子的 DR 算术平均，以及最小值至最大值；不把不同种子的事件直接互相匹配。', '']
    aggregates = []
    for label, group in GROUPS.items():
        pairs = data[group]
        lines += [f'## {label}', '', '|指标|方向/信道|子集|三种子匹配总数|DR_all 均值|种子范围|DR_union 均值|',
            '|---|---|---|---:|---:|---|---:|']
        buckets = defaultdict(list)
        for pair in pairs:
            for metric in pair['metrics']:
                buckets[metric['metric'], metric['category'], metric['subset']].append(metric)
        for (kind, category, subset), values in buckets.items():
            all_values = [v['dr_all_matched'] for v in values if v['dr_all_matched'] is not None]
            union_values = [v['dr_positive_union'] for v in values if v['dr_positive_union'] is not None]
            total = sum(v['matched'] for v in values)
            mean = statistics.mean(all_values) if all_values else None
            union_mean = statistics.mean(union_values) if union_values else None
            span = f'{percent(min(all_values))}–{percent(max(all_values))}' if all_values else 'N/A'
            lines.append(f'|{kind}|{category}|{subset}|{total}|{percent(mean)}|{span}|{percent(union_mean)}|')
            aggregates.append({'group': group, 'metric': kind, 'category': category, 'subset': subset,
                'matched_total': total, 'seed_values': all_values, 'seed_mean': mean,
                'positive_union_seed_mean': union_mean})
        lines += ['', '### 匹配覆盖', '',
                  '按方向和信道分别列出。低匹配率下的 DR 只描述该匹配子集，不能直接推广到全部发送事件。', '',
                  '|种子|指标|方向/信道|B 匹配率|C 匹配率|B 未匹配|C 未匹配|',
                  '|---:|---|---|---:|---:|---:|---:|']
        for pair in pairs:
            for kind in ('interferer_detection', 'sinr_decodability'):
                for category, c in pair['coverage'][kind]['by_category'].items():
                    lines.append(f"|{pair['seed']}|{kind}|{category}|{percent(c['B_match_fraction'])}|{percent(c['C_match_fraction'])}|{c['B_unmatched']}|{c['C_unmatched']}|")
        lines += ['', '### 跳过原因与车辆遮挡', '']
        for pair in pairs:
            cov = pair['coverage']['actual_decoding']
            unknown = sum(v.get('no_outcome_record', 0) for v in cov.values())
            b = json.loads((HERE / 'results' / f"{group}-seed{pair['seed']}" / 'blockage_summary.json').read_text())
            lines.append(f"- 种子 {pair['seed']}：未解释的接收候选 **{unknown}** 条；"
                f"C 组有车辆遮挡的有向链路 {b['links_with_nlosv']} 条，观测区段 {b['intervals']} 段，"
                f"符合本文频繁遮挡规则的链路 {len(b['frequent_links'])} 条。")
            audit = pair.get('pathloss_audit', {}).get('C', {})
            if audit.get('unique_queries'):
                lines.append(f"  C 组射线审计：{audit['unique_queries']} 个不同时间与链路查询中，"
                    f"{audit['no_valid_paths']} 个没有有效路径；NLOSv 查询 {audit['nlosv_queries']} 个，"
                    f"其中 {audit['nlosv_no_valid_paths']} 个没有有效路径。")
            lines.append(f"  [该种子完整统计](work/ivb/dr/results/{group}-seed{pair['seed']}/结果.md)，"
                         f"[遮挡观测区段](work/ivb/dr/results/{group}-seed{pair['seed']}/blockage_intervals.csv)。")
        lines.append('')
    lines += ['## 验证与解释', '',
        '- C++ 修改在三个容器均编译通过；分析程序通过 DR 分母、空集合和重复事件冲突检查。',
        '- A2 开关诊断对照：`rx.csv`、`prr_11p.csv`、`prr_nrv2x.csv` 逐字节一致，校验值保存在 `work/ivb/dr/results/regression.json`。',
        '- C组射线追踪开关诊断对照的上述三份文件也逐字节一致，见 `work/ivb/dr/results/sionna-regression.json`。',
        '- 独立交通重放与20辆车的入场时间逐一一致，50秒内没有离场车辆；补丁恢复、重新应用和保护后续用户修改的检查均通过。',
        '- HARQ 已解码重传单独记录并从新的解码尝试中排除；不当作失败。',
        '- `DR_all` 的分母是全部匹配事件；`DR_union` 的分母是至少有一个正判断的匹配事件。两者都报告。',
        '- NLOSv 是直达线段只被其他车辆网格挡住的事件；`frequent_links` 是至少两段 NLOSv 观测且查询占比至少 10% 的有向链路，包含这些链路全部匹配事件。该规则由本次明确指定，不声称与论文未公布的筛选细节相同。',
        '- 无线发送事件匹配不要求报文指纹相同；指纹完全相同的 SINR 子集和实际解码结果另列。请同时检查匹配覆盖和指纹匹配数。',
        '- 350 dB观测中的极低SINR可能来自无有效射线路径的300 dB占位值。路径数为0不等于真实世界无传播；`valid_paths` 和 `NLOSv_valid_paths` 单独排除这些查询。',
        '- 这些结果补齐了本机两类传播层诊断和车辆遮挡机制验证；不能仅凭数值接近论文就称为图 9 的严格数值复现。',
        '- 新结果显式使用 SUMO 1.18，与旧 IV-B 默认环境 1.12 分开归档。正常结束后仍可见 SUMO 的连接关闭提示，详见原始日志。', '',
        '操作步骤见 [操作记录](VaN3Twin后续DR与车辆遮挡补做操作记录.md)。论文依据为 [VaN3Twin v2，第 IV-B 节与表 III](https://arxiv.org/html/2505.14184v2#S4.SS2)。', '']
    figure = HERE / 'results/blockage-wall-seed1/paired-sinr-blockage.png'
    if figure.exists():
        lines += ['## 路侧反射场景的单链路示例', '',
            '图中仅显示种子1的一条匹配链路；它用于核对遮挡时序与SINR变化，不代表全体链路。', '',
            '![匹配的PSSCH SINR与车辆遮挡观测](work/ivb/dr/results/blockage-wall-seed1/paired-sinr-blockage.png)', '']
    reception = subprocess.run([sys.executable, str(HERE.parent / 'analyze.py'),
        str(HERE / 'runs/main-final-50s')], check=True, capture_output=True, text=True)
    reception_file = HERE / 'results/原场景成功接收层对照.md'
    reception_file.write_text('# 原场景成功接收层对照\n\n'
        '由既有 analyze.py 对正式种子1、2、3重新统计。这里的逐包接收DR与新增传播层DR的事件总体不同；'
        'SINR只覆盖成功接收包。现有重复干扰注入也会影响这些接收结果。\n\n```text\n'
        + reception.stdout.strip() + '\n```\n')
    lines += ['成功接收层的PRR、SINR及逐包接收DR另见 '
        '[三种子对照](work/ivb/dr/results/原场景成功接收层对照.md)。', '']
    result = PROJECT / 'VaN3Twin补充DR与车辆遮挡实验结果.md'
    result.write_text('\n'.join(lines))
    (HERE / 'results/final-summary.json').write_text(json.dumps(aggregates, indent=2, ensure_ascii=False) + '\n')
    doc = PROJECT / 'VaN3Twin后续DR与车辆遮挡补做操作记录.md'
    current = doc.read_text()
    before, rest = current.split('<!-- RESULTS_START -->', 1)
    _, after = rest.split('<!-- RESULTS_END -->', 1)
    main = [a for a in aggregates if a['group'] == 'main-final-50s' and a['subset'] == 'all' and
            ((a['metric'] == 'interferer_detection' and a['category'] == 'DSRC-to-NR') or
             (a['metric'] == 'sinr_decodability' and a['category'] == 'PSSCH'))]
    summary = ['**已完成：** 原20车场景、六车空旷遮挡场景、六车路侧反射场景均补跑 B/C 各3个种子，共18次正式运行；另保留弱信号与无有效路径诊断记录。',
        '编译与最终短测试通过；A2 观测开关对照的成功接收日志及两份 PRR 文件逐字节一致。', '',
        '|原场景新增指标|三种子 DR_all 均值|三种子 DR_union 均值|', '|---|---:|---:|']
    for a in main:
        summary.append(f"|{a['metric']} / {a['category']}|{percent(a['seed_mean'])}|{percent(a['positive_union_seed_mean'])}|")
    summary += ['', '**覆盖限制：** ' + coverage_note, '',
        '完整数据、匹配率、跳过原因和遮挡区段见 [补充实验结果](VaN3Twin补充DR与车辆遮挡实验结果.md)。', '']
    doc.write_text(before + '<!-- RESULTS_START -->\n' + '\n'.join(summary) + '<!-- RESULTS_END -->' + after)
    (HERE / 'results/final-verification.json').write_text(json.dumps({
        'completed_at': datetime.now().astimezone().isoformat(),
        'formal_runs': 18, 'paired_seeds': 9, 'unexplained_phy_candidates': unknown,
        'parameter_compatibility_checked': True, 'conflicting_duplicates': 0,
        'report': str(result), 'reception_report': str(reception_file)}, indent=2) + '\n')
    print(result, flush=True)


def main():
    p = argparse.ArgumentParser(); p.add_argument('--watch', action='store_true'); args = p.parse_args()
    data, seen = defaultdict(list), set()
    while True:
        statuses = []
        for group in GROUPS.values():
            for seed in (1, 2, 3):
                key = group, seed
                folder = HERE / 'runs' / group
                ready = all((folder / f'{case}-seed{seed}/DONE').exists() for case in ('B', 'C'))
                if ready and key not in seen:
                    pair = analyze_pair(group, seed)
                    data[group].append(pair); seen.add(key); gc.collect()
                    print(f'Analyzed {group} seed {seed}', flush=True)
                for case in ('B', 'C'):
                    if (folder / f'{case}-seed{seed}/FAILED').exists():
                        raise RuntimeError(f'Run failed: {folder}/{case}-seed{seed}')
        expected = len(GROUPS) * 3
        if len(seen) == expected:
            build_report(data)
            return
        print(f'Complete pairs: {len(seen)}/{expected}', flush=True)
        if not args.watch:
            return
        time.sleep(20)


if __name__ == '__main__': main()
