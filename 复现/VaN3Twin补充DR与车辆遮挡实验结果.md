# VaN3Twin 补充 DR 与车辆遮挡实验结果

日期：2026-11-14。仅纳入 `main-final-50s`、`blockage-final`、`blockage-wall` 中 B/C 均有 DONE 的种子 1、2、3，共18次正式运行。

**已定位现有共存模块的重复干扰注入问题，会影响SINR。** 本轮维持既有物理实现，去重仅用于候选事件数，详见 [核查记录](work/ivb/dr/干扰重复注入核查.md)。这些诊断结果不能当作共存模块实现已验证正确的证据。

原场景为 20 辆车、50 秒；遮挡验证为 6 辆车、30 秒。两组均使用最大 3 次交互、SUMO 1.18，启用相同的 LOS 和天线高度修正。

**三组正式运行均保持120 dB传播过滤上限。** 空旷金属车身场景可能没有求得有效射线路径，上游用300 dB占位并过滤；路侧反射场景在车辆环路之外增加一面墙，允许绕过车辆的反射传播，并审计有效路径数。额外350 dB程序仅用于诊断占位值，不混入下列正式均值。

SINR 判据为 10 dB。干扰检测按两个方向的实际门限分别计算。实际解码仅使用完整报文指纹相同、两边均有明确结果的子集。

**匹配覆盖限制：** 原场景 DSRC→NR 的严格时刻匹配率仅为 1.88%～2.03%（按种子与B/C分别计算）；该方向的DR只描述这些匹配候选，不能推广到全部发送事件。

下表给出各个种子的 DR 算术平均，以及最小值至最大值；不把不同种子的事件直接互相匹配。

## 原20车场景（120 dB）

|指标|方向/信道|子集|三种子匹配总数|DR_all 均值|种子范围|DR_union 均值|
|---|---|---|---:|---:|---|---:|
|interferer_detection|DSRC-to-NR|all|2673|13.19%|9.64%–16.59%|16.11%|
|interferer_detection|DSRC-to-NR|NLOSv|0|N/A|N/A|N/A|
|interferer_detection|DSRC-to-NR|frequent_links|0|N/A|N/A|N/A|
|interferer_detection|NR-to-DSRC|all|825037|16.07%|15.95%–16.19%|16.71%|
|interferer_detection|NR-to-DSRC|NLOSv|0|N/A|N/A|N/A|
|interferer_detection|NR-to-DSRC|frequent_links|0|N/A|N/A|N/A|
|sinr_decodability|PSCCH|all|154061|7.00%|5.99%–8.71%|7.30%|
|sinr_decodability|PSCCH|NLOSv|0|N/A|N/A|N/A|
|sinr_decodability|PSCCH|frequent_links|0|N/A|N/A|N/A|
|sinr_decodability|PSSCH|all|382451|7.81%|6.84%–9.54%|8.25%|
|sinr_decodability|PSSCH|NLOSv|0|N/A|N/A|N/A|
|sinr_decodability|PSSCH|frequent_links|0|N/A|N/A|N/A|
|actual_decoding|PSCCH|all|154061|2.21%|2.15%–2.31%|2.27%|
|sinr_decodability_same_payload|PSCCH|all|154061|7.00%|5.99%–8.71%|7.30%|
|actual_decoding|PSSCH|all|313|0.00%|0.00%–0.00%|0.00%|
|sinr_decodability_same_payload|PSSCH|all|392|3.58%|2.53%–4.64%|3.60%|

### 匹配覆盖

按方向和信道分别列出。低匹配率下的 DR 只描述该匹配子集，不能直接推广到全部发送事件。

|种子|指标|方向/信道|B 匹配率|C 匹配率|B 未匹配|C 未匹配|
|---:|---|---|---:|---:|---:|---:|
|1|interferer_detection|DSRC-to-NR|1.89%|1.88%|44740|44999|
|1|interferer_detection|NR-to-DSRC|97.07%|98.71%|8566|3710|
|1|sinr_decodability|PSCCH|82.09%|95.79%|11545|2327|
|1|sinr_decodability|PSSCH|82.10%|95.74%|28612|5844|
|2|interferer_detection|DSRC-to-NR|1.94%|1.97%|44485|43907|
|2|interferer_detection|NR-to-DSRC|97.29%|95.59%|7490|12390|
|2|sinr_decodability|PSCCH|82.81%|92.96%|10427|3808|
|2|sinr_decodability|PSSCH|82.82%|92.93%|25890|9503|
|3|interferer_detection|DSRC-to-NR|2.03%|2.03%|44784|44852|
|3|interferer_detection|NR-to-DSRC|96.99%|98.33%|8470|4641|
|3|sinr_decodability|PSCCH|82.32%|95.33%|10929|2496|
|3|sinr_decodability|PSSCH|82.27%|95.33%|27236|6193|

### 跳过原因与车辆遮挡

- 种子 1：未解释的接收候选 **0** 条；C 组有车辆遮挡的有向链路 0 条，观测区段 0 段，符合本文频繁遮挡规则的链路 0 条。
  [该种子完整统计](work/ivb/dr/results/main-final-50s-seed1/结果.md)，[遮挡观测区段](work/ivb/dr/results/main-final-50s-seed1/blockage_intervals.csv)。
- 种子 2：未解释的接收候选 **0** 条；C 组有车辆遮挡的有向链路 0 条，观测区段 0 段，符合本文频繁遮挡规则的链路 0 条。
  [该种子完整统计](work/ivb/dr/results/main-final-50s-seed2/结果.md)，[遮挡观测区段](work/ivb/dr/results/main-final-50s-seed2/blockage_intervals.csv)。
- 种子 3：未解释的接收候选 **0** 条；C 组有车辆遮挡的有向链路 0 条，观测区段 0 段，符合本文频繁遮挡规则的链路 0 条。
  [该种子完整统计](work/ivb/dr/results/main-final-50s-seed3/结果.md)，[遮挡观测区段](work/ivb/dr/results/main-final-50s-seed3/blockage_intervals.csv)。

## 六车空旷遮挡验证（120 dB）

|指标|方向/信道|子集|三种子匹配总数|DR_all 均值|种子范围|DR_union 均值|
|---|---|---|---:|---:|---|---:|
|interferer_detection|DSRC-to-NR|all|1422|0.08%|0.00%–0.23%|0.08%|
|interferer_detection|DSRC-to-NR|NLOSv|42|0.00%|0.00%–0.00%|N/A|
|interferer_detection|DSRC-to-NR|frequent_links|449|0.21%|0.00%–0.62%|0.21%|
|interferer_detection|NR-to-DSRC|all|63435|3.08%|2.91%–3.17%|3.08%|
|interferer_detection|NR-to-DSRC|NLOSv|1957|100.00%|100.00%–100.00%|100.00%|
|interferer_detection|NR-to-DSRC|frequent_links|14541|13.45%|12.92%–13.79%|13.45%|
|sinr_decodability|PSCCH|all|11422|0.90%|0.57%–1.45%|0.92%|
|sinr_decodability|PSCCH|NLOSv|0|N/A|N/A|N/A|
|sinr_decodability|PSCCH|frequent_links|7317|0.90%|0.08%–1.89%|0.92%|
|sinr_decodability|PSSCH|all|28379|0.70%|0.37%–1.19%|0.71%|
|sinr_decodability|PSSCH|NLOSv|0|N/A|N/A|N/A|
|sinr_decodability|PSSCH|frequent_links|18115|0.59%|0.13%–1.18%|0.60%|
|actual_decoding|PSCCH|all|11422|1.19%|0.51%–1.64%|1.21%|
|sinr_decodability_same_payload|PSCCH|all|11422|0.90%|0.57%–1.45%|0.92%|
|actual_decoding|PSSCH|all|0|N/A|N/A|N/A|
|sinr_decodability_same_payload|PSSCH|all|0|N/A|N/A|N/A|

### 匹配覆盖

按方向和信道分别列出。低匹配率下的 DR 只描述该匹配子集，不能直接推广到全部发送事件。

|种子|指标|方向/信道|B 匹配率|C 匹配率|B 未匹配|C 未匹配|
|---:|---|---|---:|---:|---:|---:|
|1|interferer_detection|DSRC-to-NR|11.00%|11.00%|3519|3519|
|1|interferer_detection|NR-to-DSRC|95.26%|100.00%|1020|0|
|1|sinr_decodability|PSCCH|90.92%|100.00%|365|0|
|1|sinr_decodability|PSSCH|91.03%|100.00%|904|0|
|2|interferer_detection|DSRC-to-NR|13.18%|13.18%|3420|3420|
|2|interferer_detection|NR-to-DSRC|95.30%|100.00%|1050|0|
|2|sinr_decodability|PSCCH|90.71%|100.00%|393|0|
|2|sinr_decodability|PSSCH|90.76%|100.00%|971|0|
|3|interferer_detection|DSRC-to-NR|11.79%|11.79%|3501|3501|
|3|interferer_detection|NR-to-DSRC|95.37%|100.00%|1050|0|
|3|sinr_decodability|PSCCH|90.84%|100.00%|396|0|
|3|sinr_decodability|PSSCH|91.02%|100.00%|954|0|

### 跳过原因与车辆遮挡

- 种子 1：未解释的接收候选 **0** 条；C 组有车辆遮挡的有向链路 11 条，观测区段 33 段，符合本文频繁遮挡规则的链路 9 条。
  [该种子完整统计](work/ivb/dr/results/blockage-final-seed1/结果.md)，[遮挡观测区段](work/ivb/dr/results/blockage-final-seed1/blockage_intervals.csv)。
- 种子 2：未解释的接收候选 **0** 条；C 组有车辆遮挡的有向链路 11 条，观测区段 33 段，符合本文频繁遮挡规则的链路 9 条。
  [该种子完整统计](work/ivb/dr/results/blockage-final-seed2/结果.md)，[遮挡观测区段](work/ivb/dr/results/blockage-final-seed2/blockage_intervals.csv)。
- 种子 3：未解释的接收候选 **0** 条；C 组有车辆遮挡的有向链路 11 条，观测区段 33 段，符合本文频繁遮挡规则的链路 9 条。
  [该种子完整统计](work/ivb/dr/results/blockage-final-seed3/结果.md)，[遮挡观测区段](work/ivb/dr/results/blockage-final-seed3/blockage_intervals.csv)。

## 六车路侧反射场景（120 dB）

|指标|方向/信道|子集|三种子匹配总数|DR_all 均值|种子范围|DR_union 均值|
|---|---|---|---:|---:|---|---:|
|interferer_detection|DSRC-to-NR|all|909|1.67%|0.00%–3.01%|1.67%|
|interferer_detection|DSRC-to-NR|NLOSv|18|100.00%|100.00%–100.00%|100.00%|
|interferer_detection|DSRC-to-NR|frequent_links|274|6.04%|0.00%–11.57%|6.04%|
|interferer_detection|DSRC-to-NR|valid_paths|909|1.67%|0.00%–3.01%|1.67%|
|interferer_detection|DSRC-to-NR|NLOSv_valid_paths|18|100.00%|100.00%–100.00%|100.00%|
|interferer_detection|NR-to-DSRC|all|66555|0.00%|0.00%–0.00%|0.00%|
|interferer_detection|NR-to-DSRC|NLOSv|2997|0.00%|0.00%–0.00%|0.00%|
|interferer_detection|NR-to-DSRC|frequent_links|22185|0.00%|0.00%–0.00%|0.00%|
|interferer_detection|NR-to-DSRC|valid_paths|66555|0.00%|0.00%–0.00%|0.00%|
|interferer_detection|NR-to-DSRC|NLOSv_valid_paths|2997|0.00%|0.00%–0.00%|0.00%|
|sinr_decodability|PSCCH|all|12576|2.06%|1.87%–2.34%|2.11%|
|sinr_decodability|PSCCH|NLOSv|1154|15.65%|14.25%–16.54%|15.83%|
|sinr_decodability|PSCCH|frequent_links|8471|2.66%|2.28%–3.00%|2.72%|
|sinr_decodability|PSCCH|valid_paths|12576|2.06%|1.87%–2.34%|2.11%|
|sinr_decodability|PSCCH|NLOSv_valid_paths|1154|15.65%|14.25%–16.54%|15.83%|
|sinr_decodability|PSSCH|all|31208|2.26%|2.19%–2.37%|2.30%|
|sinr_decodability|PSSCH|NLOSv|2829|16.00%|15.04%–17.04%|16.27%|
|sinr_decodability|PSSCH|frequent_links|20944|2.42%|2.17%–2.78%|2.47%|
|sinr_decodability|PSSCH|valid_paths|31208|2.26%|2.19%–2.37%|2.30%|
|sinr_decodability|PSSCH|NLOSv_valid_paths|2829|16.00%|15.04%–17.04%|16.27%|
|actual_decoding|PSCCH|all|12576|1.12%|0.60%–1.49%|1.14%|
|sinr_decodability_same_payload|PSCCH|all|12576|2.06%|1.87%–2.34%|2.11%|
|actual_decoding|PSSCH|all|0|N/A|N/A|N/A|
|sinr_decodability_same_payload|PSSCH|all|0|N/A|N/A|N/A|

### 匹配覆盖

按方向和信道分别列出。低匹配率下的 DR 只描述该匹配子集，不能直接推广到全部发送事件。

|种子|指标|方向/信道|B 匹配率|C 匹配率|B 未匹配|C 未匹配|
|---:|---|---|---:|---:|---:|---:|
|1|interferer_detection|DSRC-to-NR|6.15%|6.15%|3711|3711|
|1|interferer_detection|NR-to-DSRC|100.00%|100.00%|0|0|
|1|sinr_decodability|PSCCH|100.00%|100.00%|0|0|
|1|sinr_decodability|PSSCH|100.00%|100.00%|0|0|
|2|interferer_detection|DSRC-to-NR|11.81%|11.81%|3474|3474|
|2|interferer_detection|NR-to-DSRC|100.00%|100.00%|0|0|
|2|sinr_decodability|PSCCH|100.00%|100.00%|0|0|
|2|sinr_decodability|PSSCH|100.00%|100.00%|0|0|
|3|interferer_detection|DSRC-to-NR|5.06%|5.06%|3768|3768|
|3|interferer_detection|NR-to-DSRC|100.00%|100.00%|0|0|
|3|sinr_decodability|PSCCH|100.00%|100.00%|0|0|
|3|sinr_decodability|PSSCH|100.00%|100.00%|0|0|

### 跳过原因与车辆遮挡

- 种子 1：未解释的接收候选 **0** 条；C 组有车辆遮挡的有向链路 12 条，观测区段 36 段，符合本文频繁遮挡规则的链路 12 条。
  C 组射线审计：42430 个不同时间与链路查询中，0 个没有有效路径；NLOSv 查询 2461 个，其中 0 个没有有效路径。
  [该种子完整统计](work/ivb/dr/results/blockage-wall-seed1/结果.md)，[遮挡观测区段](work/ivb/dr/results/blockage-wall-seed1/blockage_intervals.csv)。
- 种子 2：未解释的接收候选 **0** 条；C 组有车辆遮挡的有向链路 12 条，观测区段 36 段，符合本文频繁遮挡规则的链路 12 条。
  C 组射线审计：43815 个不同时间与链路查询中，0 个没有有效路径；NLOSv 查询 2647 个，其中 0 个没有有效路径。
  [该种子完整统计](work/ivb/dr/results/blockage-wall-seed2/结果.md)，[遮挡观测区段](work/ivb/dr/results/blockage-wall-seed2/blockage_intervals.csv)。
- 种子 3：未解释的接收候选 **0** 条；C 组有车辆遮挡的有向链路 12 条，观测区段 36 段，符合本文频繁遮挡规则的链路 12 条。
  C 组射线审计：44450 个不同时间与链路查询中，0 个没有有效路径；NLOSv 查询 2668 个，其中 0 个没有有效路径。
  [该种子完整统计](work/ivb/dr/results/blockage-wall-seed3/结果.md)，[遮挡观测区段](work/ivb/dr/results/blockage-wall-seed3/blockage_intervals.csv)。

## 验证与解释

- C++ 修改在三个容器均编译通过；分析程序通过 DR 分母、空集合和重复事件冲突检查。
- A2 开关诊断对照：`rx.csv`、`prr_11p.csv`、`prr_nrv2x.csv` 逐字节一致，校验值保存在 `work/ivb/dr/results/regression.json`。
- C组射线追踪开关诊断对照的上述三份文件也逐字节一致，见 `work/ivb/dr/results/sionna-regression.json`。
- 独立交通重放与20辆车的入场时间逐一一致，50秒内没有离场车辆；补丁恢复、重新应用和保护后续用户修改的检查均通过。
- HARQ 已解码重传单独记录并从新的解码尝试中排除；不当作失败。
- `DR_all` 的分母是全部匹配事件；`DR_union` 的分母是至少有一个正判断的匹配事件。两者都报告。
- NLOSv 是直达线段只被其他车辆网格挡住的事件；`frequent_links` 是至少两段 NLOSv 观测且查询占比至少 10% 的有向链路，包含这些链路全部匹配事件。该规则由本次明确指定，不声称与论文未公布的筛选细节相同。
- 无线发送事件匹配不要求报文指纹相同；指纹完全相同的 SINR 子集和实际解码结果另列。请同时检查匹配覆盖和指纹匹配数。
- 350 dB观测中的极低SINR可能来自无有效射线路径的300 dB占位值。路径数为0不等于真实世界无传播；`valid_paths` 和 `NLOSv_valid_paths` 单独排除这些查询。
- 这些结果补齐了本机两类传播层诊断和车辆遮挡机制验证；不能仅凭数值接近论文就称为图 9 的严格数值复现。
- 新结果显式使用 SUMO 1.18，与旧 IV-B 默认环境 1.12 分开归档。正常结束后仍可见 SUMO 的连接关闭提示，详见原始日志。

操作步骤见 [操作记录](VaN3Twin后续DR与车辆遮挡补做操作记录.md)。论文依据为 [VaN3Twin v2，第 IV-B 节与表 III](https://arxiv.org/html/2505.14184v2#S4.SS2)。

## 路侧反射场景的单链路示例

图中仅显示种子1的一条匹配链路；它用于核对遮挡时序与SINR变化，不代表全体链路。

![匹配的PSSCH SINR与车辆遮挡观测](work/ivb/dr/results/blockage-wall-seed1/paired-sinr-blockage.png)

成功接收层的PRR、SINR及逐包接收DR另见 [三种子对照](work/ivb/dr/results/原场景成功接收层对照.md)。

<!-- FOLLOWUP_FIXED_V2 -->
后续已开始修复物理层重复干扰注入，并以5次交互和稳定消息标识开展独立重跑。本文保留旧18次运行的结果；新修改和新结果见 [IV-B修正与5次交互复现记录](VaN3Twin第IV-B节修正与5次交互复现记录.md)。
