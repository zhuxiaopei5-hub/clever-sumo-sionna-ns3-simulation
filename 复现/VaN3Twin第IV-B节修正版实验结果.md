# VaN3Twin 第 IV-B 节修正版实验结果

汇总时间：2026-11-15T12:34:54.007196+08:00。两份20车场景，A3/B/C各3个种子，共18次50秒运行；完整RT使用最大5次交互。

**修正版物理派发已通过完整运行审计：同一发送对每个异技术接收机只登记一次。** B/C共12次运行全部完成独立接收机总体核验，无重复注入；接收候选无未解释结果。

A3是注入RT的LOS判断、关闭共存的基线，B启用共存与解析传播，C启用共存与RT传播。本轮与旧3次交互同时改变了物理派发、频率和NR最大发送次数，不能把新旧结果之差全部归因于某一项修复。

## 本轮解决了什么

- 重复干扰注入由物理发送入口修复；统计中不再容忍重复候选。
- DSRC→NR按生成端消息标识配对，保留严格同时刻统计、应用内容一致子集和完整PSDU一致子集。
- 使用5次交互，统一5.9 GHz/10 MHz共信道，并补充真正发生车辆遮挡的20车城市场景变体。
- 增加接收车辆分组和5%、10%、20%阈值下的入选车辆集合；原事件分组、链路分组继续保留。

## 仓库原20车城市场景

|统计方式|指标|子集|三种子匹配总数|DR_all种子均值|DR_union种子均值|
|---|---|---|---:|---:|---:|
|严格发送时刻配对|interferer_detection / DSRC-to-NR|all|1494|14.31%|16.59%|
|严格发送时刻配对|interferer_detection / DSRC-to-NR|NLOSv|0|N/A|N/A|
|严格发送时刻配对|interferer_detection / DSRC-to-NR|frequent_receivers|0|N/A|N/A|
|严格发送时刻配对|interferer_detection / NR-to-DSRC|all|472288|14.66%|15.18%|
|严格发送时刻配对|interferer_detection / NR-to-DSRC|NLOSv|0|N/A|N/A|
|严格发送时刻配对|interferer_detection / NR-to-DSRC|frequent_receivers|0|N/A|N/A|
|严格发送时刻配对|sinr_decodability / PSCCH|all|78773|6.15%|6.32%|
|严格发送时刻配对|sinr_decodability / PSCCH|NLOSv|0|N/A|N/A|
|严格发送时刻配对|sinr_decodability / PSCCH|frequent_receivers|0|N/A|N/A|
|严格发送时刻配对|sinr_decodability / PSSCH|all|235346|6.36%|6.60%|
|严格发送时刻配对|sinr_decodability / PSSCH|NLOSv|0|N/A|N/A|
|严格发送时刻配对|sinr_decodability / PSSCH|frequent_receivers|0|N/A|N/A|
|消息配对|message_interferer_detection / DSRC-to-NR|all|132428|16.35%|19.83%|
|消息配对|message_interferer_detection / DSRC-to-NR|NLOSv|0|N/A|N/A|
|消息配对|message_interferer_detection / DSRC-to-NR|frequent_receivers|0|N/A|N/A|

均值按种子分别计算后取算术平均；空子集为N/A。各个方向和两种DR分母不能混用。

### DSRC→NR匹配覆盖和发送时间偏移

|种子|旧式严格时刻：B/C覆盖|消息标识：B/C覆盖|配对数|应用内容相同|PSDU相同|发送时间差中位数/P95/最大值（ms）|
|---:|---|---|---:|---:|---:|---|
|1|1.12% / 1.11%|98.19% / 97.52%|44464|32338|0|0.003702/0.011924/0.719634|
|2|0.72% / 0.71%|97.15% / 96.61%|43538|32162|0|0.004072/0.10115/0.572928|
|3|1.45% / 1.49%|96.40% / 99.47%|44426|32560|0|0.003944/0.011034/0.562773|

消息配对包含各自实际接入时序的变化，不视为冻结同一时刻只替换传播模型的反事实对照。协议封装后的PSDU相同和应用内容相同分别报告。完整PHY解码DR仍只比较指纹相同的接收尝试，其样本数见逐种子表；小样本的0%不解释为全体消息没有差异。

### 车辆遮挡与有效路径

- 种子1：NLOSv有向链路0条，观测区段0段；10%规则入选接收车辆：无。
  C组有效路径审计：392910个活跃查询，71302个无有效路径；NLOSv查询0个，其中0个无有效路径。
  接收车辆阈值敏感性：`{"0.05": [], "0.1": [], "0.2": []}`。
  [完整统计](work/ivb/ivb-fixed/results/native-d5-seed1/结果.md)，[遮挡观测区段](work/ivb/ivb-fixed/results/native-d5-seed1/blockage_intervals.csv)。
- 种子2：NLOSv有向链路0条，观测区段0段；10%规则入选接收车辆：无。
  C组有效路径审计：398875个活跃查询，71789个无有效路径；NLOSv查询0个，其中0个无有效路径。
  接收车辆阈值敏感性：`{"0.05": [], "0.1": [], "0.2": []}`。
  [完整统计](work/ivb/ivb-fixed/results/native-d5-seed2/结果.md)，[遮挡观测区段](work/ivb/ivb-fixed/results/native-d5-seed2/blockage_intervals.csv)。
- 种子3：NLOSv有向链路0条，观测区段0段；10%规则入选接收车辆：无。
  C组有效路径审计：384075个活跃查询，69934个无有效路径；NLOSv查询0个，其中0个无有效路径。
  接收车辆阈值敏感性：`{"0.05": [], "0.1": [], "0.2": []}`。
  [完整统计](work/ivb/ivb-fixed/results/native-d5-seed3/结果.md)，[遮挡观测区段](work/ivb/ivb-fixed/results/native-d5-seed3/blockage_intervals.csv)。

### PRR、成功接收层与SINR分布

[三种子接收层完整统计](work/ivb/ivb-fixed/results/native-d5-reception.md)。

![三配置SINR分布及车辆遮挡接收群体](work/ivb/ivb-fixed/results/native-d5-sinr.png)

图中成功接收包和NR接收缓冲内、SCI筛选前的候选信号分别显示，不能将两个总体混用。曲线使用原始2 dB直方图，没有拟合或调整为高斯分布；入选车辆为空时明确显示空面板。

## 20车城市混合车流与车辆遮挡

|统计方式|指标|子集|三种子匹配总数|DR_all种子均值|DR_union种子均值|
|---|---|---|---:|---:|---:|
|严格发送时刻配对|interferer_detection / DSRC-to-NR|all|1139|11.51%|15.20%|
|严格发送时刻配对|interferer_detection / DSRC-to-NR|NLOSv|35|34.49%|68.52%|
|严格发送时刻配对|interferer_detection / DSRC-to-NR|frequent_receivers|97|6.42%|8.25%|
|严格发送时刻配对|interferer_detection / NR-to-DSRC|all|466855|28.93%|30.17%|
|严格发送时刻配对|interferer_detection / NR-to-DSRC|NLOSv|24359|57.35%|58.53%|
|严格发送时刻配对|interferer_detection / NR-to-DSRC|frequent_receivers|0|N/A|N/A|
|严格发送时刻配对|sinr_decodability / PSCCH|all|58353|3.02%|3.09%|
|严格发送时刻配对|sinr_decodability / PSCCH|NLOSv|2438|21.51%|22.40%|
|严格发送时刻配对|sinr_decodability / PSCCH|frequent_receivers|5762|4.21%|4.32%|
|严格发送时刻配对|sinr_decodability / PSSCH|all|174080|3.27%|3.36%|
|严格发送时刻配对|sinr_decodability / PSSCH|NLOSv|7267|22.28%|23.13%|
|严格发送时刻配对|sinr_decodability / PSSCH|frequent_receivers|17191|4.59%|4.73%|
|消息配对|message_interferer_detection / DSRC-to-NR|all|131075|8.82%|12.73%|
|消息配对|message_interferer_detection / DSRC-to-NR|NLOSv|6282|43.75%|74.66%|
|消息配对|message_interferer_detection / DSRC-to-NR|frequent_receivers|12444|11.33%|14.95%|

均值按种子分别计算后取算术平均；空子集为N/A。各个方向和两种DR分母不能混用。

### DSRC→NR匹配覆盖和发送时间偏移

|种子|旧式严格时刻：B/C覆盖|消息标识：B/C覆盖|配对数|应用内容相同|PSDU相同|发送时间差中位数/P95/最大值（ms）|
|---:|---|---|---:|---:|---:|---|
|1|1.03% / 1.00%|98.24% / 95.37%|43018|32332|0|0.00354/0.01081/0.608232|
|2|0.68% / 0.68%|97.79% / 97.59%|44337|34198|0|0.003941/0.054717/0.610211|
|3|0.84% / 0.84%|97.17% / 97.37%|43720|33146|0|0.003953/0.011018/0.508695|

消息配对包含各自实际接入时序的变化，不视为冻结同一时刻只替换传播模型的反事实对照。协议封装后的PSDU相同和应用内容相同分别报告。完整PHY解码DR仍只比较指纹相同的接收尝试，其样本数见逐种子表；小样本的0%不解释为全体消息没有差异。

### 车辆遮挡与有效路径

- 种子1：NLOSv有向链路254条，观测区段739段；10%规则入选接收车辆：veh17。
  C组有效路径审计：395146个活跃查询，133696个无有效路径；NLOSv查询22082个，其中12711个无有效路径。
  接收车辆阈值敏感性：`{"0.05": ["veh11", "veh13", "veh17", "veh18", "veh19", "veh4", "veh7"], "0.1": ["veh17"], "0.2": []}`。
  [完整统计](work/ivb/ivb-fixed/results/urban-nlosv-d5-seed1/结果.md)，[遮挡观测区段](work/ivb/ivb-fixed/results/urban-nlosv-d5-seed1/blockage_intervals.csv)。
- 种子2：NLOSv有向链路255条，观测区段722段；10%规则入选接收车辆：veh17。
  C组有效路径审计：391285个活跃查询，132092个无有效路径；NLOSv查询22063个，其中12969个无有效路径。
  接收车辆阈值敏感性：`{"0.05": ["veh11", "veh13", "veh17", "veh18", "veh19", "veh4", "veh7"], "0.1": ["veh17"], "0.2": []}`。
  [完整统计](work/ivb/ivb-fixed/results/urban-nlosv-d5-seed2/结果.md)，[遮挡观测区段](work/ivb/ivb-fixed/results/urban-nlosv-d5-seed2/blockage_intervals.csv)。
- 种子3：NLOSv有向链路255条，观测区段728段；10%规则入选接收车辆：veh17。
  C组有效路径审计：386279个活跃查询，129787个无有效路径；NLOSv查询20528个，其中12011个无有效路径。
  接收车辆阈值敏感性：`{"0.05": ["veh11", "veh13", "veh17", "veh18", "veh19", "veh4", "veh7"], "0.1": ["veh17"], "0.2": []}`。
  [完整统计](work/ivb/ivb-fixed/results/urban-nlosv-d5-seed3/结果.md)，[遮挡观测区段](work/ivb/ivb-fixed/results/urban-nlosv-d5-seed3/blockage_intervals.csv)。

### PRR、成功接收层与SINR分布

[三种子接收层完整统计](work/ivb/ivb-fixed/results/urban-nlosv-d5-reception.md)。

![三配置SINR分布及车辆遮挡接收群体](work/ivb/ivb-fixed/results/urban-nlosv-d5-sinr.png)

图中成功接收包和NR接收缓冲内、SCI筛选前的候选信号分别显示，不能将两个总体混用。曲线使用原始2 dB直方图，没有拟合或调整为高斯分布；入选车辆为空时明确显示空面板。

## 收尾修正与运行稳定性

首次自动汇总因车辆标签不一致停止。源码的txTrackerSetup按车辆编号给预分配设备贴标签，而启动回调按SUMO实际入场顺序分配设备；原场景中veh12/veh14、veh15/veh17出现交换。干扰计算及注入使用设备和MobilityModel对象，这些标签仅用于诊断日志。分析现根据nodes.csv中的实际节点绑定对干扰日志双端标签作一一映射，再检查物理发送、活跃时间和几何。不改原始CSV、不放宽匹配时间、不合并物理发送；每次运行的映射保存在summary.json。新增标签交换和不完整绑定拒绝测试，全部16项分析测试通过。

18次运行中6次使用RT进程自动恢复，合计9次。日志显示Dr.Jit/nanothread断言退出（退出码−6）；代理重放最近车辆位置并重新请求未完成的RT查询，未用解析模型代替失败请求。恢复会清空RT缓存并重新求解，可能改变3 m缓存阈值内的位置应用状态及采样序列；因此这批结果属于含已记录恢复的完整运行，不能宣称全部为无中断或逐比特可重放实验。

|场景|配置|种子|RT恢复次数|
|---|---|---:|---:|
|native-d5|A3|2|1|
|native-d5|B|3|1|
|native-d5|C|2|1|
|native-d5|C|3|1|
|urban-nlosv-d5|A3|3|4|
|urban-nlosv-d5|C|3|1|

其余运行恢复次数为0；完整记录见 `work/ivb/ivb-fixed/results/runtime-recovery.json` 及各运行的 `restarts.txt`。

## 验证与复现边界

- 三配置的程序、运行库、补丁、场景网格、交通输入和诊断脚本校验值一致性已检查；配置间预期的共存开关和LOS-only差异单独核验。
- 两车/四车边界实验、16项分析测试、补丁恢复与未知修改保护、A2/C观测开关逐字节对照均通过。
- 新增车辆离场时间记录；事件统计只纳入发送和接收车辆在场期间。
- 无有效路径时的300 dB值是求解器占位输出，超过原120 dB传播过滤上限；未进入接收缓冲不自动当成解码失败。
- 城市混合车流使用简化金属长方体车身和自行明确的高车身车辆比例，不能代替论文未完整公开的原几何、交通和车辆尺寸。
- 论文未公布频繁NLOSv车辆的完整选择规则，本轮明确阈值并给出敏感性；数值不要求人为接近论文百分比。
- 论文表I的5.89 GHz与IV-B表III/IV的5.9 GHz不一致；本轮采用IV-B共信道值。RSRP阈值的21 dB表述及NR发送次数参数映射仍有解释边界，详见操作记录。
- NR解析信道仍沿用仓库的V2V_Highway配置，不能仅凭论文的城市场景和标准引用断言与作者实际模型类一致；−93 dBm是本程序明确设置的Wi-Fi灵敏度，NR另保留120 dB传播过滤门限。
- Sionna环境、每源10000采样、50秒和3个ns-3种子属于本机明确配置；没有声称这些未完全公开条件与作者完全一致。
- 本轮完成可复跑的IV-B共存机制验证、诊断修正和公开参数对齐；严格数值复现仍受原始场景及统计细节缺失限制。未开展论文实测数据验证和IV-C可扩展性实验。

[操作与参数记录](VaN3Twin第IV-B节修正与5次交互复现记录.md)。论文依据：[VaN3Twin v2，第IV-B节](https://arxiv.org/html/2505.14184v2)。
