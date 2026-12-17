#!/usr/bin/env python3
"""Wait for the exact revised matrix, audit all runs, plot and publish Markdown locally."""
import argparse
from collections import defaultdict
from datetime import datetime
import gc
import json
import hashlib
from pathlib import Path
import statistics
import subprocess
import sys
import time

from analyze_diagnostics import percent

HERE=Path(__file__).resolve().parent
PROJECT=HERE.parents[2]
GROUPS={'native-d5':'仓库原20车城市场景','urban-nlosv-d5':'20车城市混合车流与车辆遮挡'}
CASES=('A3','B','C')


def atomic(path,content):
    tmp=path.with_name(path.name+'.tmp');tmp.write_text(content);tmp.replace(path)


def completed(case,group,seed):return (HERE/f'runs/{group}/{case}-seed{seed}/DONE').exists()


def verify_metadata(group,seed):
    base=HERE/'runs'/group
    meta={case:json.loads((base/f'{case}-seed{seed}/metadata.json').read_text()) for case in CASES}
    keys=('seed','sim_time','depth','binary_sha256','runtime_libraries_sha256','patch_manifest',
        'base_patch_manifest','scene_sha256','scene_assets_sha256','sumo_inputs_sha256',
        'configured_vehicles','diagnostic_scripts_sha256','common_frequency_hz','position_threshold_m','project_configs_sha256')
    for key in keys:
        if not meta['A3'][key]==meta['B'][key]==meta['C'][key]:raise ValueError(f'{group} seed{seed}: {key} differs')
    for case,m in meta.items():
        assert m['case']==case and m['seed']==seed and m['depth']==5 and m['sim_time']==50,(case,m)
        assert m['common_frequency_hz']==5900000000
        assert len(m['configured_vehicles'])==20
        counts={tech:list(m['configured_vehicles'].values()).count(tech) for tech in ('NR-V2X','DSRC')}
        assert counts=={'NR-V2X':10,'DSRC':10},counts
        assert ('--interference=false' if case=='A3' else '--interference=true') in m['command']
        assert ('VAN3TWIN_LOS_ONLY' in m['settings'])==(case in ('A3','B'))
    return meta


def analyze_pair(group,seed):
    out=HERE/f'results/{group}-seed{seed}';base=HERE/'runs'/group
    subprocess.run([sys.executable,str(HERE/'analyze_fixed.py'),str(base/f'B-seed{seed}'),
        str(base/f'C-seed{seed}'),'--output',str(out)],check=True,stdout=subprocess.DEVNULL)
    subprocess.run([sys.executable,str(HERE/'summarize_blockage.py'),str(base/f'C-seed{seed}'),
        '--output',str(out)],check=True,stdout=subprocess.DEVNULL)
    data=json.loads((out/'summary.json').read_text())
    for case,audit in data['physical_dispatch_audit'].items():
        assert audit['receiver_population_from_inputs'] and audit['duplicate_injections']==0,audit
        assert audit['max_copies_per_transmission_receiver']==1,audit
    unknown=sum(v.get('no_outcome_record',0) for v in data['coverage']['actual_decoding'].values())
    if unknown:raise ValueError(f'{group} seed{seed}: {unknown} unexplained candidates')
    if not data['semantic_interference']['coverage']['application_hashes_collected']:
        raise ValueError('Application payload identity was not recorded')
    (out/'ANALYZED').touch()
    return data


def mean_defined(values):
    values=[v for v in values if v is not None]
    return statistics.mean(values) if values else None


def aggregate(pairs):
    buckets=defaultdict(list)
    for p in pairs:
        for metric in p['metrics']:
            buckets[metric['metric'],metric['category'],metric['subset']].append(metric)
        for metric in p['semantic_interference']['metrics']:
            buckets['message_interferer_detection','DSRC-to-NR',metric['subset']].append(metric)
    return [dict(metric=k[0],category=k[1],subset=k[2],matched_total=sum(v['matched'] for v in values),
        seed_values=[v['dr_all_matched'] for v in values],
        seed_mean=mean_defined([v['dr_all_matched'] for v in values]),
        union_seed_mean=mean_defined([v['dr_positive_union'] for v in values])) for k,values in buckets.items()]


def summarize(data):
    now=datetime.now().astimezone().isoformat()
    aggregates={group:aggregate(pairs) for group,pairs in data.items()}
    recovery=[]
    for group in GROUPS:
        for case in CASES:
            for seed in (1,2,3):
                path=HERE/f'runs/{group}/{case}-seed{seed}/restarts.txt'
                events=path.read_text().splitlines() if path.exists() else []
                recovery.append(dict(group=group,case=case,seed=seed,restarts=len(events),events=events))
    recovered_runs=sum(r['restarts']>0 for r in recovery)
    restarts=sum(r['restarts'] for r in recovery)
    atomic(HERE/'results/runtime-recovery.json',json.dumps(recovery,ensure_ascii=False,indent=2)+'\n')
    lines=['# VaN3Twin 第 IV-B 节修正版实验结果','',
        f'汇总时间：{now}。两份20车场景，A3/B/C各3个种子，共18次50秒运行；完整RT使用最大5次交互。','',
        '**修正版物理派发已通过完整运行审计：同一发送对每个异技术接收机只登记一次。** '
        'B/C共12次运行全部完成独立接收机总体核验，无重复注入；接收候选无未解释结果。','',
        'A3是注入RT的LOS判断、关闭共存的基线，B启用共存与解析传播，C启用共存与RT传播。'
        '本轮与旧3次交互同时改变了物理派发、频率和NR最大发送次数，不能把新旧结果之差全部归因于某一项修复。','',
        '## 本轮解决了什么','',
        '- 重复干扰注入由物理发送入口修复；统计中不再容忍重复候选。',
        '- DSRC→NR按生成端消息标识配对，保留严格同时刻统计、应用内容一致子集和完整PSDU一致子集。',
        '- 使用5次交互，统一5.9 GHz/10 MHz共信道，并补充真正发生车辆遮挡的20车城市场景变体。',
        '- 增加接收车辆分组和5%、10%、20%阈值下的入选车辆集合；原事件分组、链路分组继续保留。','']
    for group,label in GROUPS.items():
        pairs=sorted(data[group],key=lambda d:d['seed']);agg=aggregates[group]
        lines += [f'## {label}','',
            '|统计方式|指标|子集|三种子匹配总数|DR_all种子均值|DR_union种子均值|',
            '|---|---|---|---:|---:|---:|']
        for a in agg:
            if (a['subset'] not in ('all','NLOSv','frequent_receivers') or
                a['metric'] not in ('message_interferer_detection','interferer_detection','sinr_decodability')):continue
            mode='消息配对' if a['metric']=='message_interferer_detection' else '严格发送时刻配对'
            lines.append(f"|{mode}|{a['metric']} / {a['category']}|{a['subset']}|{a['matched_total']}|{percent(a['seed_mean'])}|{percent(a['union_seed_mean'])}|")
        lines += ['', '均值按种子分别计算后取算术平均；空子集为N/A。各个方向和两种DR分母不能混用。','',
            '### DSRC→NR匹配覆盖和发送时间偏移','',
            '|种子|旧式严格时刻：B/C覆盖|消息标识：B/C覆盖|配对数|应用内容相同|PSDU相同|发送时间差中位数/P95/最大值（ms）|',
            '|---:|---|---|---:|---:|---:|---|']
        for p in pairs:
            strict=p['coverage']['interferer_detection']['by_category']['DSRC-to-NR']
            sem=p['semantic_interference'];c=sem['coverage'];t=sem['timing']
            delay='/'.join('N/A' if t[k] is None else f'{t[k]/1e6:.6g}'
                for k in ('median_abs_ns','p95_abs_ns','max_abs_ns'))
            lines.append(f"|{p['seed']}|{percent(strict['B_match_fraction'])} / {percent(strict['C_match_fraction'])}|"
                f"{percent(c['B_all_candidate_match_fraction'])} / {percent(c['C_all_candidate_match_fraction'])}|"
                f"{c['matched']}|{c['same_application_payload']}|{c['same_psdu_hash']}|{delay}|")
        lines += ['', '消息配对包含各自实际接入时序的变化，不视为冻结同一时刻只替换传播模型的反事实对照。'
            '协议封装后的PSDU相同和应用内容相同分别报告。完整PHY解码DR仍只比较指纹相同的接收尝试，'
            '其样本数见逐种子表；小样本的0%不解释为全体消息没有差异。','',
            '### 车辆遮挡与有效路径','']
        for p in pairs:
            b=json.loads((HERE/f'results/{group}-seed{p["seed"]}/blockage_summary.json').read_text())
            a=p['pathloss_audit']['C']
            lines += [f"- 种子{p['seed']}：NLOSv有向链路{b['links_with_nlosv']}条，观测区段{b['intervals']}段；"
                f"10%规则入选接收车辆：{', '.join(p['frequent_receivers']) or '无'}。",
                f"  C组有效路径审计：{a['unique_queries']}个活跃查询，{a['no_valid_paths']}个无有效路径；"
                f"NLOSv查询{a['nlosv_queries']}个，其中{a['nlosv_no_valid_paths']}个无有效路径。",
                f"  接收车辆阈值敏感性：`{json.dumps(p['receiver_selection_sensitivity'],ensure_ascii=False)}`。",
                f"  [完整统计](work/ivb/ivb-fixed/results/{group}-seed{p['seed']}/结果.md)，"
                f"[遮挡观测区段](work/ivb/ivb-fixed/results/{group}-seed{p['seed']}/blockage_intervals.csv)。"]
        reception=subprocess.run([sys.executable,str(HERE.parent/'analyze.py'),str(HERE/'runs'/group)],
            check=True,capture_output=True,text=True)
        reception_path=HERE/f'results/{group}-reception.md'
        atomic(reception_path,'# 成功接收层统计\n\n这组数据仅覆盖成功接收包，逐包DR使用成功接收并集作分母。\n\n```text\n'+reception.stdout.strip()+'\n```\n')
        lines += ['', '### PRR、成功接收层与SINR分布','',
            f'[三种子接收层完整统计](work/ivb/ivb-fixed/results/{group}-reception.md)。','',
            f'![三配置SINR分布及车辆遮挡接收群体](work/ivb/ivb-fixed/results/{group}-sinr.png)','',
            '图中成功接收包和NR接收缓冲内、SCI筛选前的候选信号分别显示，不能将两个总体混用。'
            '曲线使用原始2 dB直方图，没有拟合或调整为高斯分布；入选车辆为空时明确显示空面板。','']
    lines += ['## 收尾修正与运行稳定性','',
        '首次自动汇总因车辆标签不一致停止。源码的txTrackerSetup按车辆编号给预分配设备贴标签，'
        '而启动回调按SUMO实际入场顺序分配设备；原场景中veh12/veh14、veh15/veh17出现交换。'
        '干扰计算及注入使用设备和MobilityModel对象，这些标签仅用于诊断日志。'
        '分析现根据nodes.csv中的实际节点绑定对干扰日志双端标签作一一映射，再检查物理发送、活跃时间和几何。'
        '不改原始CSV、不放宽匹配时间、不合并物理发送；每次运行的映射保存在summary.json。'
        '新增标签交换和不完整绑定拒绝测试，全部16项分析测试通过。','',
        f'18次运行中{recovered_runs}次使用RT进程自动恢复，合计{restarts}次。'
        '日志显示Dr.Jit/nanothread断言退出（退出码−6）；代理重放最近车辆位置并重新请求未完成的RT查询，未用解析模型代替失败请求。'
        '恢复会清空RT缓存并重新求解，可能改变3 m缓存阈值内的位置应用状态及采样序列；'
        '因此这批结果属于含已记录恢复的完整运行，不能宣称全部为无中断或逐比特可重放实验。','',
        '|场景|配置|种子|RT恢复次数|','|---|---|---:|---:|']
    for r in recovery:
        if r['restarts']:
            lines.append(f"|{r['group']}|{r['case']}|{r['seed']}|{r['restarts']}|")
    lines += ['', '其余运行恢复次数为0；完整记录见 `work/ivb/ivb-fixed/results/runtime-recovery.json` 及各运行的 `restarts.txt`。','',
        '## 验证与复现边界','',
        '- 三配置的程序、运行库、补丁、场景网格、交通输入和诊断脚本校验值一致性已检查；配置间预期的共存开关和LOS-only差异单独核验。',
        '- 两车/四车边界实验、16项分析测试、补丁恢复与未知修改保护、A2/C观测开关逐字节对照均通过。',
        '- 新增车辆离场时间记录；事件统计只纳入发送和接收车辆在场期间。',
        '- 无有效路径时的300 dB值是求解器占位输出，超过原120 dB传播过滤上限；未进入接收缓冲不自动当成解码失败。',
        '- 城市混合车流使用简化金属长方体车身和自行明确的高车身车辆比例，不能代替论文未完整公开的原几何、交通和车辆尺寸。',
        '- 论文未公布频繁NLOSv车辆的完整选择规则，本轮明确阈值并给出敏感性；数值不要求人为接近论文百分比。',
        '- 论文表I的5.89 GHz与IV-B表III/IV的5.9 GHz不一致；本轮采用IV-B共信道值。RSRP阈值的21 dB表述及NR发送次数参数映射仍有解释边界，详见操作记录。',
        '- NR解析信道仍沿用仓库的V2V_Highway配置，不能仅凭论文的城市场景和标准引用断言与作者实际模型类一致；−93 dBm是本程序明确设置的Wi-Fi灵敏度，NR另保留120 dB传播过滤门限。',
        '- Sionna环境、每源10000采样、50秒和3个ns-3种子属于本机明确配置；没有声称这些未完全公开条件与作者完全一致。',
        '- 本轮完成可复跑的IV-B共存机制验证、诊断修正和公开参数对齐；严格数值复现仍受原始场景及统计细节缺失限制。未开展论文实测数据验证和IV-C可扩展性实验。','',
        '[操作与参数记录](VaN3Twin第IV-B节修正与5次交互复现记录.md)。'
        '论文依据：[VaN3Twin v2，第IV-B节](https://arxiv.org/html/2505.14184v2)。','']
    report=PROJECT/'VaN3Twin第IV-B节修正版实验结果.md'
    atomic(report,'\n'.join(lines))
    atomic(HERE/'results/final-summary.json',json.dumps(aggregates,ensure_ascii=False,indent=2)+'\n')
    operation=PROJECT/'VaN3Twin第IV-B节修正与5次交互复现记录.md'
    text=operation.read_text();before,rest=text.split('<!-- REVISION_STATUS_START -->',1)
    _,after=rest.split('<!-- REVISION_STATUS_END -->',1)
    native=data['native-d5'];semantic_fraction=mean_defined([
        p['semantic_interference']['coverage'][f'{case}_all_candidate_match_fraction'] for p in native for case in ('B','C')])
    status=(f'**已完成：** 两份20车场景、A3/B/C各3个种子，共18次50秒正式运行，最大5次交互。'
        f'12次B/C运行全部通过每次物理发送只派发一次的审计，未解释接收候选为0。'
        f'原场景DSRC→NR按消息标识的匹配覆盖率种子/配置均值为{percent(semantic_fraction)}。\n\n'
        '[最终结果、覆盖率、时间偏移、遮挡分组与分布图](VaN3Twin第IV-B节修正版实验结果.md)。\n')
    atomic(operation,before+'<!-- REVISION_STATUS_START -->\n'+status+'<!-- REVISION_STATUS_END -->'+after)
    verification={'completed_at':now,'formal_runs':18,'paired_BC_seeds':6,'baseline_runs':6,
        'duplicate_injections':0,'unexplained_phy_candidates':0,'metadata_compatibility':True,
        'rt_recovered_runs':recovered_runs,'rt_restarts':restarts,
        'analysis_sha256':{name:hashlib.sha256((HERE/name).read_bytes()).hexdigest() for name in
            ('analyze_diagnostics.py','analyze_fixed.py','summarize_blockage.py','plot_fixed.py','finalize_fixed.py')},
        'report':str(report),'operation':str(operation)}
    atomic(HERE/'results/final-verification.json',json.dumps(verification,ensure_ascii=False,indent=2)+'\n')
    print(report,flush=True)


def main():
    p=argparse.ArgumentParser();p.add_argument('--watch',action='store_true');args=p.parse_args()
    data=defaultdict(list);seen=set()
    while True:
        done=0
        for group in GROUPS:
            for seed in (1,2,3):
                for case in CASES:
                    run=HERE/f'runs/{group}/{case}-seed{seed}'
                    if (run/'FAILED').exists():raise RuntimeError(f'Formal run failed: {run}')
                    done+=completed(case,group,seed)
                if (group,seed) not in seen and all(completed(case,group,seed) for case in ('B','C')):
                    pair=analyze_pair(group,seed);data[group].append(pair);seen.add((group,seed));gc.collect()
                    print(f'Analyzed {group} seed{seed}',flush=True)
        atomic(HERE/'results/progress.json',json.dumps({'updated_at':datetime.now().astimezone().isoformat(),
            'completed_runs':done,'expected_runs':18,'analyzed_pairs':len(seen)},indent=2)+'\n')
        if done==18:
            for group in GROUPS:
                for seed in (1,2,3):verify_metadata(group,seed)
            if (HERE/'results/PLOTS_DONE').exists():
                summarize(data);return
            print('All formal runs analyzed; waiting for container plot worker',flush=True)
        print(f'Formal runs {done}/18; paired analyses {len(seen)}/6',flush=True)
        if not args.watch:return
        time.sleep(30)


if __name__=='__main__':
    try:main()
    except BaseException:
        import traceback
        (HERE/'results/finalize-error.txt').write_text(traceback.format_exc())
        raise
