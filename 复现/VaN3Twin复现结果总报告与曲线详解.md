# VaN3Twin 复现结果总报告与曲线详解

整理日期：2026-11-15。本文汇总本项目已经保存的功能验证、场景与几何验证、早期共存实验、传播层诊断，以及修正后的正式 IV-B 实验；每张数据曲线图均解释用途、坐标、曲线、实验条件和结论边界。它是阅读结果的统一入口，具体操作及逐文件源码说明另见下列手动指南。

[完整手动复现指南与源码说明](./VaN3Twin完整手动复现指南与源码说明.md)

## 阅读导航

1. 复现结论、完成范围和版本优先级
2. 使用的工具与联合仿真链路
3. 指标定义：怎样避免把不同 DR 混用
4. 修正后正式实验：参数、18组运行、PRR、DR、匹配覆盖及遮挡
5. 最新两张 SINR 分布图：12个面板逐一说明
6. 早期功能验证和历史曲线详解
7. 正确性检查、已知限制及论文对照
8. 完整统计附录和证据索引

## 1. 复现结论、完成范围和版本优先级

**本轮实验和文档整理已完成。准确结论是：完成 VaN3Twin 的本机功能验证、IV-B 实验流程和本机场景下的共存机制对照；尚未完成论文原始数值的严格复现。**

最终 IV-B 结论以 `work/ivb/ivb-fixed/runs/{native-d5,urban-nlosv-d5}` 的18次正式运行及对应分析为准。早期结果保留用来解释实现过程和问题定位，不与最终数据拼接为一批实验，也不再沿用早期报告中未限定范围的“主要趋势已复现”表述。

|工作范围|已完成的内容|能支持的结论|
|---|---|---|
|SUMO + ns-3|速度建议、CAM开关、发射功率、车数、紧急车辆消息实验|运动、通信消息和车辆控制能联动|
|CARLA + OpenCDA + ns-3|802.11p与NR-V2X功能示例；Town06接口与场景试验|三维运动与通信链路能运行，尚无实测精度校准|
|Town06 / 自定义场景|坐标转换、网格合并、车辆槽位、遮挡/反射及演示流程|几何和接口机制检查，不等于论文实验场景|
|早期IV-B与DR诊断|3次交互、单种子5次交互、六车遮挡及路侧反射|历史诊断；共存物理结果受重复注入缺陷影响|
|修正版IV-B|2场景×A3/B/C×3种子，18次50秒、最大5次交互|本机条件下可审计的机制对照和统计结果|
|未开展的论文部分|实测数据对照、第IV-C节GPU可扩展性实验|不能声称整篇论文已复现|

## 2. 使用的工具与联合仿真链路

主实验基于 VaN3Twin 原项目及本地修正，主体代码为 C++，调度、RT适配和统计为 Python。ns-3 的本地源码标识为 `3-dev`，本文不把它误写为未经核实的某个正式发行版本。

```text
SUMO 1.18：车辆轨迹、位置、朝向、入场/离场
    │ TraCI（控制与读取交通状态）
    ▼
ns-3 / ms-van3t：CAM/CPM → MAC/PHY → 802.11p或NR-V2X
    │ TxTracker：将异技术发送登记成接收端干扰
    │ UDP：位置更新、传播损耗/时延/LOS请求
    ▼
Sionna RT 1.0.1：场景网格、材料、动态车身、射线追踪
    │ 返回信道结果
    ▼
ns-3接收结果与诊断日志 → Python事件匹配/统计 → Matplotlib图表
```

三个 Podman 容器分别负责 A3、B、C，使用相同版本的程序及运行库。RT在本机CPU的LLVM后端运行；本轮不使用GPU加速。CARLA 0.9.12与OpenCDA属于先前的三维功能验证路线，当前18组IV-B主实验的车辆运动来自SUMO。

核实环境包括 Ubuntu 22.04.5、容器Python 3.10.12、GCC 11.4、CMake 3.22.1、Sionna 1.0.1、Mitsuba 3.6.2、Dr.Jit 1.0.3。Python统计脚本可在宿主机运行，绘图使用容器已有的Matplotlib环境。硬件性能和求解器版本差异均是可比性的限制。

## 3. 指标定义：怎样避免把不同 DR 混用

### 3.1 PRR和成功接收包的SINR

PRR采用示例程序 `MetricSupervisor` 输出的 `Average PRR`，每个种子先统计，再对三个种子取算术平均。它沿用程序定义的接收机基线与监督逻辑，不能直接拿 `rx.csv` 行数除以全场发包数替代。

`rx.csv` 中SINR只覆盖成功上送至相应接收回调的包。成功包的SINR升高，可能是低SINR包被淘汰后的条件筛选结果，不能直接推出整体链路变好。本文将这一总体与PHY缓冲候选分开。

### 3.2 成功接收层逐包DR

在相同种子内，以 `(消息类型msg, 生成时间gen, 接收车rx, 发送车tx)` 组成成功接收事件键。设B/C成功接收集合为 `R_B`、`R_C`：

```text
Packet Reception DR = |R_B △ R_C| / |R_B ∪ R_C|
```

这不包括双方都未成功接收的消息，也不能把不同种子的生成时间直接混配。它描述两份仿真成功接收集合的差异，不是本轮相对于真实测量的误差。

### 3.3 传播层二值判断DR的两种分母

对已经匹配的候选事件，B/C分别作“是/否”判断：干扰是否被纳入，或SINR是否达到10 dB。记全部匹配数为 `N`，仅B判断为是的数为 `n10`，仅C为是为 `n01`，双方为是为 `n11`：

```text
DR_all   = (n10 + n01) / N
DR_union = (n10 + n01) / (n11 + n10 + n01)
```

`DR_all`包含双方均为否；`DR_union`只以至少一方为是的事件为分母。分母为零记为N/A；即使有匹配事件，若双方均判否，DR_union仍为N/A。正文中的均值均是先按种子计算后取算术平均，匹配总数另行相加；均值不等于把所有事件混合后计算一个比例。

干扰判断分方向统计：**DSRC→NR**使用原120 dB路径损耗筛选；**NR→DSRC**使用Wi-Fi接收功率和灵敏度筛选。两个方向不能混作一个指标。

### 3.4 严格事件配对、消息配对与内容相同

严格干扰配对要求发送纳秒时刻、方向、收发车辆、持续时长和频谱一致。NR PHY候选按发送时刻、PSCCH/PSSCH、收发车辆及RB集合匹配。SINR候选的默认比较允许载荷内容不同，指纹相同的更严格子集另列。

Wi-Fi使用CSMA/CA，B/C发送时刻可能有微秒级偏移，所以“严格同时刻”的DSRC→NR覆盖依旧低。新增消息配对以“站ID、CAM/CPM类型、生成纳秒、物理尝试序号、接收机”识别同一逻辑消息，保留各自实际发送时刻。它提高了消息配对覆盖，**没有提高严格同时刻配对本身的覆盖**，也不是冻结时刻只替换传播模型的反事实实验。

同一生成标识不保证应用报文相同：CPM可随各自接收状态变化。应用报文指纹和含链路层封装的完整PSDU指纹分别检查。匹配数是“发送尝试×接收机”事件数，一条广播可贡献多个事件，不解释成独立消息数量。

### 3.5 10 dB判断、实际解码与缺失候选

`sinr_decodability`只判断SINR是否≥10 dB。`actual_decoding`来自真实PHY判决/跳过日志，包含SCI、错误模型、期望传输块及HARQ等影响；实际解码对照只接受载荷指纹一致的尝试。

PHY候选总体是**已进入NR接收缓冲、SCI筛选前的信号**，包含其中后续失败的候选。传播过滤、半双工等阶段就未进入缓冲的信号不在该总体；不能把没有候选记录一律解释成解码失败。HARQ已解码跳过不记为新的解码失败。

## 4. 修正后正式实验

### 4.1 三种配置与参数

|配置|共存干扰|LOS判断|传播损耗/时延等|用途|
|---|---|---|---|---|
|A3|关闭|RT注入|解析传播|保留确定性LOS条件的无共存基线|
|B|开启|RT注入|解析传播|观察开启跨技术干扰后的结果|
|C|开启|RT|RT传播|与B作传播与共存决策对照|

A3/B仍执行RT并取LOS结果；关闭共存不表示没有同技术干扰。A3也不等于完全未修改的vanilla ms-van3t。

|参数|本轮值|说明|
|---|---|---|
|车辆/技术|20车：10辆DSRC、10辆NR-V2X|按ID偶数DSRC、奇数NR配置|
|时长/重复|50仿真秒；ns-3 RngRun=1/2/3|目录沿用seed命名；SUMO种子10、RT seed42固定，不是三套交通/RT随机种子|
|最大RT交互|5|替代旧主实验3次|
|频率/带宽|统一5.9 GHz / 10 MHz|实际Wi-Fi PHY频率和带宽另行断言|
|功率/NR numerology/MCS|30 dBm / 2 / 14|普通CAM/CPM业务|
|NR最大发送/预留周期|SlMaxTxTransNumPssch=3 / 20 ms|与最大预留资源数3分别记录，参数映射仍有解释边界|
|802.11p速率/灵敏度|3 Mbit/s / −93 dBm|不能声称NR同样显式设置了−93 dBm|
|NR传播过滤|120 dB MaxLoss|未放宽为350 dB|
|缓存/采样|3 m / 每源10000采样、最多10000路径|不是论文完整公开的原始取值集合|
|天线/材料|各向同性、垂直极化；混合场景静态混凝土、车身金属|普通车天线1.8 m；高车身车辆3.3 m|
|NR解析模型|仓库V2V_Highway配置|不能声称已唯一对应论文实际使用的模型类|

### 4.2 两份场景为什么要分别看

`native-d5`保留仓库原20车场景，是最终修正条件下的原场景参考。本次几何分类中没有NLOSv事件，因此不能用它验证频繁车辆遮挡结论。

`urban-nlosv-d5`沿用原道路拓扑，构建明确记录的混合车流。ID 2、8、14、20为7×2.4×3 m高车身车辆，其余5×1.8×1.5 m。车身为简化金属长方体，按SUMO车头中心向后移半个车长，普通车车身中心0.75 m、高车中心1.5 m；天线分别为1.8/3.3 m。高车ID在查看新结果之前固定。尺寸改变也可能改变SUMO交通状态，因此这是独立场景变体，不能把它与原场景数据合并。

### 4.3 18次运行、耗时和恢复情况

每次运行均有DONE、退出码0和完成标记。下表为实际墙钟耗时，并非模拟时长；三个容器各顺序运行6次，可并行执行不同配置。

|场景|种子|A3|B|C|
|---|---|---|---|---|
|native-d5|1|64.7分钟 / 恢复0次|69.8分钟 / 恢复0次|68.4分钟 / 恢复0次|
|native-d5|2|61.9分钟 / 恢复1次|61.6分钟 / 恢复0次|66.4分钟 / 恢复1次|
|native-d5|3|56.2分钟 / 恢复0次|63.7分钟 / 恢复1次|68.3分钟 / 恢复1次|
|urban-nlosv-d5|1|61.2分钟 / 恢复0次|78.3分钟 / 恢复0次|78.3分钟 / 恢复0次|
|urban-nlosv-d5|2|53.8分钟 / 恢复0次|62.7分钟 / 恢复0次|62.2分钟 / 恢复0次|
|urban-nlosv-d5|3|62.0分钟 / 恢复4次|49.5分钟 / 恢复0次|52.2分钟 / 恢复1次|

### 4.4 PRR与成功接收层差异

本表使用各次运行的原始ns3.log和rx.csv重新汇总，百分数保留两位。它同时说明：RT不必使每种技术的PRR都降低；单看一条SINR曲线不能解释所有应用结果。

|场景|配置|802.11p PRR|NR-V2X PRR|
|---|---|---|---|
|native-d5|A3|72.50%|95.77%|
|native-d5|B|67.10%|93.69%|
|native-d5|C|79.83%|87.48%|
|urban-nlosv-d5|A3|72.14%|95.82%|
|urban-nlosv-d5|B|67.58%|92.90%|
|urban-nlosv-d5|C|69.75%|72.28%|

|场景|B/C接收集合对照|种子1 DR|种子2 DR|种子3 DR|DR种子均值|
|---|---|---|---|---|---|
|native-d5|DSRC|31.88%|35.32%|31.21%|32.80%|
|native-d5|NR-V2X|20.36%|22.74%|22.69%|21.93%|
|urban-nlosv-d5|DSRC|22.31%|22.71%|22.56%|22.53%|
|urban-nlosv-d5|NR-V2X|38.07%|35.51%|35.92%|36.50%|

成功接收包的SINR补充统计如下：n和分布统计合并三个种子，不是三个种子均值。NLOS占比只按rx.csv的los标志，不等于几何审计的NLOSv比例，也不能用来选择频繁车辆组。

|场景|配置|技术|成功接收样本n|SINR均值（dB）|总体标准差（dB）|记录NLOS占比|
|---|---|---|---|---|---|---|
|native-d5|A3|DSRC|69708|36.28|11.22|0.01%|
|native-d5|A3|NR-V2X|90525|33.05|14.68|29.96%|
|native-d5|B|DSRC|64012|35.94|11.74|0.00%|
|native-d5|B|NR-V2X|88352|33.20|14.59|29.41%|
|native-d5|C|DSRC|79161|29.41|11.76|22.49%|
|native-d5|C|NR-V2X|82724|32.03|11.85|27.19%|
|urban-nlosv-d5|A3|DSRC|68186|38.49|9.52|6.50%|
|urban-nlosv-d5|A3|NR-V2X|87016|32.30|15.27|36.96%|
|urban-nlosv-d5|B|DSRC|63166|38.03|10.30|6.32%|
|urban-nlosv-d5|B|NR-V2X|85669|32.18|15.37|36.09%|
|urban-nlosv-d5|C|DSRC|65593|32.20|12.93|11.17%|
|urban-nlosv-d5|C|NR-V2X|61234|33.49|13.83|13.85%|

原场景NR PRR由A3的95.77%降至B的93.69%，C为87.48%；混合场景分别为95.82%、92.90%、72.28%。原场景DSRC的C组PRR为79.83%，高于B的67.10%，所以本轮不支持“RT总会降低PRR”的笼统结论。没有实测数据，无法仅凭PRR大小判定哪组更接近现实。

### 4.5 传播层主要DR结果

表中“严格”表示严格时刻/资源身份配对；“消息”表示各自实际发送时刻下的逻辑消息配对。PSCCH为控制信道，PSSCH为数据信道。所有默认SINR候选比较均另有载荷相同子集，详见第8节。

|场景|指标/配对|方向或信道|子集|匹配总数|DR_all均值|DR_union均值|
|---|---|---|---|---|---|---|
|native-d5|严格干扰|DSRC-to-NR|all|1494|14.31%|16.59%|
|native-d5|严格干扰|NR-to-DSRC|all|472288|14.66%|15.18%|
|native-d5|消息干扰|DSRC-to-NR|all|132428|16.35%|19.83%|
|native-d5|应用内容相同的消息干扰|DSRC-to-NR|same_application_payload|97060|16.18%|19.76%|
|native-d5|严格SINR≥10 dB|PSCCH|all|78773|6.15%|6.32%|
|native-d5|严格SINR≥10 dB|PSSCH|all|235346|6.36%|6.60%|
|native-d5|严格SINR≥10 dB|PSSCH|NLOSv|0|N/A|N/A|
|native-d5|严格SINR≥10 dB|PSSCH|frequent_receivers|0|N/A|N/A|
|native-d5|同指纹实际解码|PSCCH|all|78773|1.50%|1.52%|
|native-d5|同指纹实际解码|PSSCH|all|297|0.40%|1.28%|
|urban-nlosv-d5|严格干扰|DSRC-to-NR|all|1139|11.51%|15.20%|
|urban-nlosv-d5|严格干扰|NR-to-DSRC|all|466855|28.93%|30.17%|
|urban-nlosv-d5|消息干扰|DSRC-to-NR|all|131075|8.82%|12.73%|
|urban-nlosv-d5|应用内容相同的消息干扰|DSRC-to-NR|same_application_payload|99676|8.92%|12.94%|
|urban-nlosv-d5|严格SINR≥10 dB|PSCCH|all|58353|3.02%|3.09%|
|urban-nlosv-d5|严格SINR≥10 dB|PSSCH|all|174080|3.27%|3.36%|
|urban-nlosv-d5|严格SINR≥10 dB|PSSCH|NLOSv|7267|22.28%|23.13%|
|urban-nlosv-d5|严格SINR≥10 dB|PSSCH|frequent_receivers|17191|4.59%|4.73%|
|urban-nlosv-d5|同指纹实际解码|PSCCH|all|58353|0.99%|1.00%|
|urban-nlosv-d5|同指纹实际解码|PSSCH|all|15|0.00%|0.00%|

混合场景中，发生NLOSv的PSSCH候选有7,267个匹配事件，DR_all均值22.28%，高于全体候选的3.27%。这说明在本次“发生遮挡事件”条件下B/C的10 dB判断分歧更明显；它不等于频繁遮挡车辆组，也没有证明C必然是真值。

PSSCH实际解码同指纹对照仅有原场景297、混合场景15个匹配事件；混合场景只有一个种子有样本。该15个事件上的0%不能写成“NR全部消息解码无差异”。更不能把10 dB判据DR当作实际包接收DR。

### 4.6 匹配覆盖、内容一致性与发送偏移

|场景|种子|严格DSRC→NR覆盖B/C|消息覆盖B/C|消息匹配|应用内容相同|PSDU相同|时差中位数/P95/最大值（ms）|
|---|---|---|---|---|---|---|---|
|native-d5|1|1.12%/1.11%|98.19%/97.52%|44464|32338|0|0.003702 / 0.011924 / 0.719634|
|native-d5|2|0.72%/0.71%|97.15%/96.61%|43538|32162|0|0.004072 / 0.10115 / 0.572928|
|native-d5|3|1.45%/1.49%|96.40%/99.47%|44426|32560|0|0.003944 / 0.011034 / 0.562773|
|urban-nlosv-d5|1|1.03%/1.00%|98.24%/95.37%|43018|32332|0|0.00354 / 0.01081 / 0.608232|
|urban-nlosv-d5|2|0.68%/0.68%|97.79%/97.59%|44337|34198|0|0.003941 / 0.054717 / 0.610211|
|urban-nlosv-d5|3|0.84%/0.84%|97.17%/97.37%|43720|33146|0|0.003953 / 0.011018 / 0.508695|

原场景97.56%、混合场景97.25%的“平均覆盖率”，是B/C两侧×三个种子共六个覆盖比例的算术平均，并非全部候选合并后的一次计数比。覆盖改善来自逻辑身份配对，表中严格同时刻覆盖仍只有约0.7%—1.5%。

原场景132,428个消息匹配事件中97,060个应用内容相同（73.29%）；混合场景131,075个中99,676个相同（76.05%）。两场景DSRC完整PSDU一致数均为0。对“同一报文”的要求越严格，可比较总体越小，必须随结论一起报告。

### 4.7 遮挡、频繁接收车辆和有效路径

几何分类采用服务端实际缓存网格：直达线段有静态遮挡先记NLOS-static，仅有第三方车身阻挡才记NLOSv，端点自己的车身排除在该第三方分类之外。原场景三种子NLOSv均为0。

`frequent_links`按有向链路至少两段NLOSv观测且NLOSv查询占比≥10%选择；`frequent_receivers`在同技术来向链路上汇总接收车辆，至少两段且占比≥10%，再纳入发往所选车辆的全部事件。事件NLOSv和频繁组不是相同筛选；查询占比也不是精确时间占比。

|场景|种子|NLOSv有向链路|观测区段|C中NLOSv路径查询|其中无有效路径|10%规则接收车|
|---|---|---|---|---|---|---|
|native-d5|1|0|0|0|0|无|
|native-d5|2|0|0|0|0|无|
|native-d5|3|0|0|0|0|无|
|urban-nlosv-d5|1|254|739|22082|12711|veh17|
|urban-nlosv-d5|2|255|722|22063|12969|veh17|
|urban-nlosv-d5|3|255|728|20528|12011|veh17|

混合场景三个种子的阈值敏感性一致：5%选中veh4、veh7、veh11、veh13、veh17、veh18、veh19；10%只选veh17；20%为空。veh17为NR车，所以最新混合场景图右上与右中面板实际上是同一批NR成功接收数据。不能把仅一辆入选车说成一个广泛覆盖的车辆群体。

无有效路径时上游返回300 dB占位值，超过120 dB过滤上限。它反映当前采样/求解没有得到路径，不能解释成真实物理空间没有任何传播。`valid_paths`用C存在有效RT路径作条件筛选：

|场景|NR→DSRC子集|匹配总数|DR_all均值|DR_union均值|
|---|---|---|---|---|
|native-d5|all|472288|14.66%|15.18%|
|native-d5|valid_paths|393222|1.40%|1.40%|
|native-d5|NLOSv|0|N/A|N/A|
|native-d5|NLOSv_valid_paths|0|N/A|N/A|
|urban-nlosv-d5|all|466855|28.93%|30.17%|
|urban-nlosv-d5|valid_paths|325850|3.95%|3.95%|
|urban-nlosv-d5|NLOSv|24359|57.35%|58.53%|
|urban-nlosv-d5|NLOSv_valid_paths|10399|4.75%|4.75%|

原场景NR→DSRC DR_all由全体14.66%变为有效路径子集1.40%；混合场景由28.93%变为3.95%，NLOSv则由57.35%变为4.75%。这表明无路径/过滤事件对总体差异有重要贡献。条件筛选改变了总体，不能只挑一个比例宣布“真实差异消失”或“模型更准确”。

## 5. 最新SINR图：12个面板逐一说明

### 5.1 两图共同的读法

横轴为SINR（dB），纵轴为概率密度（1/dB）。采用2 dB原始直方图的阶梯线，曲线面积为1；纵轴不是成功率，也不是包数。不同面板的纵轴可能自动缩放，跨面板峰高不能直接比较。蓝色A3、橙色B、绿色C；图例n为参与该条分布的样本数。三个种子的样本直接合并画分布，包数更多的种子权重更大，和上文“先按种子计算再平均”的DR不同。

每张图三行依次为：两技术成功接收包合并、仅NR成功接收包、已进入NR缓冲的PSSCH候选。左列全部活跃车辆；右列按C组选出的频繁NLOSv接收车辆，同一个集合应用到A3/B/C。右列包括发往这些车辆的全部相关事件，并不限于某个时刻恰好NLOSv。

图中没有高斯拟合、没有为了匹配论文而平滑。它们是本机实际分布，不能仅凭形状相似宣称论文图7/8已严格复现。

### 5.2 曲线图1：原20车城市场景

![native-d5三配置SINR分布](./work/ivb/ivb-fixed/results/native-d5-sinr.png)

[原尺寸PNG](./work/ivb/ivb-fixed/results/native-d5-sinr.png)；[可缩放SVG](./work/ivb/ivb-fixed/results/native-d5-sinr.svg)；[样本数与绘图元数据](./work/ivb/ivb-fixed/results/native-d5-sinr.json)

|面板|统计总体|A3样本|B样本|C样本|
|---|---|---|---|---|
|左上|两技术成功接收合并|160,233|152,364|161,885|
|右上|频繁NLOSv接收车辆的两技术成功接收|0|0|0|
|左中|全体NR成功接收|90,525|88,352|82,724|
|右中|频繁NLOSv接收车辆的NR成功接收|0|0|0|
|左下|全体PSSCH缓冲候选|278,250|278,280|251,025|
|右下|频繁NLOSv接收车辆的PSSCH缓冲候选|0|0|0|

**左上：两种技术成功包合并。** 用来观察全场成功接收SINR的总体形状。A3/B接近，C在约25—30 dB附近更集中；但C的技术构成、接收包数不同，不能仅据这一面板断言每条链路SINR下降。需要与左中和PRR表合看。

**右上：频繁NLOSv车辆的两技术成功包。** 此面板为空，因为没有车辆满足预先定义的筛选规则。空白本身说明原场景未提供所需车辆遮挡样本；它不是“遮挡组性能等于零”。

**左中：仅NR成功接收包。** 去除DSRC混合权重，便于对照NR分布。A3/B呈现较明显的低SINR和较高SINR两段聚集；C较集中、结构不同，但仍有肩部和尾部，未验证为高斯。B/C成功NR包平均SINR约33.20/32.03 dB，NR PRR约93.69%/87.48%。

**右中：频繁NLOSv车辆的NR成功包。** 与右上同样因筛选集合为空而不适用。它的作用是防止以其他场景或历史六车数据填补原场景不存在的车辆遮挡证据。

**左下：SCI筛选前的PSSCH缓冲候选。** 包括已进缓冲但未成功解码的候选，分布有很低SINR的尾部，能揭示仅看成功包时被隐藏的低质量候选。A3/B在较高SINR位置有聚集，C形状不同。B/C样本数不同，且候选须先经过传播等过滤；这不是全体空中发送，也不是已经严格B/C配对后的同一事件集合。

**右下：频繁NLOSv车辆的PSSCH缓冲候选。** 由于没有入选接收车而为空。即使左下样本很多，也不能自动构造右下所需的目标群体。

### 5.3 曲线图2：20车城市混合车流与车辆遮挡场景

![urban-nlosv-d5三配置SINR分布](./work/ivb/ivb-fixed/results/urban-nlosv-d5-sinr.png)

[原尺寸PNG](./work/ivb/ivb-fixed/results/urban-nlosv-d5-sinr.png)；[可缩放SVG](./work/ivb/ivb-fixed/results/urban-nlosv-d5-sinr.svg)；[样本数与绘图元数据](./work/ivb/ivb-fixed/results/urban-nlosv-d5-sinr.json)

|面板|统计总体|A3样本|B样本|C样本|
|---|---|---|---|---|
|左上|两技术成功接收合并|155,202|148,835|126,827|
|右上|频繁NLOSv接收车辆的两技术成功接收|8,957|8,852|5,904|
|左中|全体NR成功接收|87,016|85,669|61,234|
|右中|频繁NLOSv接收车辆的NR成功接收|8,957|8,852|5,904|
|左下|全体PSSCH缓冲候选|267,976|272,218|182,666|
|右下|频繁NLOSv接收车辆的PSSCH缓冲候选|27,800|28,270|17,780|

**左上：两技术成功包合并。** 用来查看混合车流下的总体分布。A3/B在约40 dB附近更集中，C分布形状重排、在约25—30 dB有较强聚集。C总成功样本126,827少于B的148,835；曲线均作面积归一化，不能用某处密度高低直接比较接收总量。

**右上：频繁NLOSv接收车辆的两技术成功包。** 10%规则只选出NR车veh17，因此这里实际只有NR数据。它展示同一预选接收车在三种模型下的分布，A3/B/C样本分别8,957/8,852/5,904；不能作为多种技术群体的独立对照证据。

**左中：全体NR成功接收包。** 这是避免两种技术混合权重的关键面板。C的成功NR包平均SINR33.49 dB，高于B的32.18 dB，但C的NR PRR72.28%低于B的92.90%。这正说明“成功包条件下的SINR更高”不等于整体通信更好；未接收成功的低质量事件不能在这张图里看到。

**右中：频繁NLOSv接收车的NR成功包。** 因只选择veh17，该图与右上使用完全相同的数据，形状及样本数相同。它保留在图内是为了统一版式和解释统计层次，不能把两面板重复出现当成两份独立验证。

**左下：全体PSSCH缓冲候选。** 观察成功/失败筛选之前的候选SINR结构。C有182,666个样本，少于B的272,218；传播无路径/MaxLoss过滤、接入时序及接收状态均可能改变候选总体。因此本面板用于描述分布，配对DR应读取第4节或附录，不能直接从两条非配对密度线推算DR。

**右下：veh17的PSSCH缓冲候选。** A3/B/C样本27,800/28,270/17,780，用于检查在明确接收车辆上的候选分布差异。它包括发往veh17的全部候选，并不只包括NLOSv瞬间；对应频繁车辆组PSSCH配对DR_all为4.59%，而逐事件NLOSv子集为22.28%，两者不能混称为同一个“遮挡DR”。

## 6. 早期功能验证和历史曲线详解

以下结果保留完整的功能与诊断价值。除SUMO应用控制和CARLA接口验证外，所有发生在物理派发修复前的共存性能图均明确标为历史版本；统计去重不能消除仿真时已经重复加入接收机的干扰功率。

### 6.1 SUMO + ns-3：车辆控制功能结果

早期V2I实验记录了一次23 dBm运行的PRR=0.332076、平均时延0.18338 ms。它证明了交通与通信流程可运行，不能代替IV-B多技术共存实验。后续通过切换CAM、建议速度、功率和车辆数检查控制响应。

基础V2I原始值见 [v2i-20261026-112133.csv](./ivb-code-export/ns-3-dev/results/v2i-20261026-112133.csv)。原始结果集中在 [历史results目录](./ivb-code-export/ns-3-dev/results)。该目录可用作这些历史图的数据来源；其中的旧ns-3代码导出不能视为最终修正版源码。

### 6.2 曲线图3：开启/关闭CAM时veh5的速度

![veh5开启和关闭CAM的实际速度](./work/results/veh5-speed-comparison.png)

- **目的：** 检查“车辆状态上报→路侧应用→速度建议→车辆运动”是否联动，是基础功能验收图。
- **坐标与曲线：** 横轴仿真时间（s），纵轴veh5实际速度（km/h）；蓝色CAM开启并采用25 km/h建议，橙色CAM关闭。约100秒单次运行。
- **输入及代码：** [plot_vehicle_speed.py](./ivb-code-export/ns-3-dev/results/plot_vehicle_speed.py)，读取同目录traffic-on.xml和traffic-off.xml。
- **怎样读：** 对照同一辆车在开关条件下的速度轨迹，观察建议是否能改变其行为；横轴对应SUMO交通时间，不是墙钟运行时间。
- **结论与边界：** 支持应用控制链路有效。路口等待、跟车和停车也会影响速度，不能把所有速度下降归因于通信；这不是PRR或SINR图，也不能代表全场车辆。

### 6.3 曲线图4：25/40 km/h建议与关闭CAM

![veh5三种建议条件下的速度](./work/results/veh5-speed-25-40-off.png)

- **目的：** 在开关试验之外，验证应用参数改变后控制行为是否按预期响应。
- **坐标与曲线：** 横轴仿真时间（s），纵轴veh5实际速度（km/h）；蓝色25 km/h、绿色40 km/h、橙色关闭CAM。
- **输入及代码：** [compare_speed_limits.py](./ivb-code-export/ns-3-dev/results/compare_speed_limits.py)，输入traffic-on.xml、traffic-on-40.xml和traffic-off.xml。
- **怎样读：** 观察三条轨迹是否在交通条件允许时表现出不同限速水平。实际速度无需始终等于建议速度，上限与瞬时运动状态有区别。
- **结论与边界：** 验证了建议速度的参数化控制；三个单次单车样本不提供置信区间，不能推出一般道路的拥堵改善量或通信可靠性。

### 6.4 曲线图5：不同发射功率下veh5的速度

![veh5发射功率对照](./work/results/veh5-power-comparison.png)

- **目的：** 检查无线参数改变能否传递到应用控制轨迹，作为继续查看消息事件的线索。
- **坐标与曲线：** 横轴时间（s），纵轴veh5实际速度（km/h）；蓝色23 dBm、橙色0 dBm，灰色虚线为40 km/h建议。
- **输入及代码：** [compare_tx_power.py](./ivb-code-export/ns-3-dev/results/compare_tx_power.py)，读取traffic-on-40.xml与traffic-on-40-p0.xml。
- **怎样读：** 两条速度轨迹的差异提示低功率可能造成建议接收不连续，但速度是无线、应用超时和交通约束共同作用的结果。
- **结论与边界：** 这是单次应用行为对照，不能仅凭曲线证明每次偏离40 km/h都由弱信号导致。需要下图把DENM接收/超时与控制上限联系起来。

### 6.5 曲线图6：DENM事件、应用速度上限和实际速度

![veh5控制事件与速度](./work/results/veh5-control-events.png)

- **目的：** 将无线消息事件与控制指令的因果顺序核对，解释上一张功率试验中的应用超时行为。
- **坐标与面板：** 两个面板共用时间（s）。上图纵轴为实际速度（km/h），灰色参考值40/75；下图纵轴为应用设定最高速度（km/h），灰色阶梯线表示设定值，绿色点表示收到DENM后设40，橙色叉表示接收超时后恢复75。
- **输入及代码：** [plot_control_events.py](./ivb-code-export/ns-3-dev/results/plot_control_events.py)，读取control-p0-events.log和traffic-on-40-p0-events.xml；条件为0 dBm。
- **怎样读：** 先看下图事件是否正确改变速度上限，再看上图实际车辆如何受限。上限改变是应用动作，实际加减速受车辆动力学、路口和前车影响。
- **结论与边界：** 接收后设置40、超时恢复75的控制逻辑得到日志与图的对应验证；实际速度低于上限不表示控制失败，也不表示每次降速都有DENM触发。

### 6.6 曲线图7：10车/20车场景中veh8的速度

![veh8在10车和20车场景中的速度](./work/results/veh8-10-vs-20.png)

- **目的：** 验证自建路由与车数扩展后仍能运行，并观察同一车辆在不同交通规模中的表现。
- **坐标与曲线：** 横轴时间（s），纵轴veh8实际速度（km/h）；蓝色10车、橙色20车，灰色虚线40 km/h建议。23 dBm、约100秒。
- **输入及代码：** [compare_vehicle_counts.py](./ivb-code-export/ns-3-dev/results/compare_vehicle_counts.py)，读取traffic-10-40-p23.xml和traffic-20-40-p23.xml。
- **补充数值：** 对共同10辆车先算每车平均速度再平均，两个场景为39.98/37.92 km/h。它与图中的单辆veh8轨迹不是同一个统计量。
- **结论与边界：** 支持场景扩展及轨迹对照流程有效。交通密度、跟车和无线竞争同时变化，不能仅用该图分离无线拥塞贡献，不能外推为车数增加的普遍规律。

### 6.7 紧急车辆提醒与CARLA/OpenCDA功能验证

紧急车辆三个示例分别运行得到下表。功率不同且是独立示例，不能进行公平的跨技术性能排名。

|技术|功率|PRR|平均时延（ms）|原始CSV|
|---|---:|---:|---:|---|
|802.11p|30 dBm|0.922995|0.195262|[v2v-eva-20261027-205141.csv](./ivb-code-export/ns-3-dev/results/v2v-eva-20261027-205141.csv)|
|LTE-V2X|23 dBm|0.986544|16.2784|[v2v-ltev2x-20261027-211019.csv](./ivb-code-export/ns-3-dev/results/v2v-ltev2x-20261027-211019.csv)|
|NR-V2X|23 dBm|0.982040|12.2898|[v2v-nrv2x-20261027-211903.csv](./ivb-code-export/ns-3-dev/results/v2v-nrv2x-20261027-211903.csv)|

CARLA 0.9.12 + OpenCDA + ns-3已完成802.11p和NR-V2X的三维功能示例。历史汇总为：

|指标|802.11p|NR-V2X|
|---|---:|---:|
|有汇总节点数|14|18|
|CAM发送/接收总数|1,051 / 1,208|1,260 / 20,038|
|CPM发送/接收总数|946 / 2,130|1,025 / 16,832|

证据：[802.11p日志](./work/results/carla-experiment/carla-80211p-20261028-172539.log)、[NR-V2X日志](./work/results/carla-experiment/carla-nrv2x-20261029-123754.log)。广播会一发多收，不能将接收总数÷发送总数称为PRR；装备率和实际参与车辆也不相同。历史中疑似同CAM显示两次的问题缺少完整最终核验，不列为已解决或已证实重复接收。

### 6.8 Town06的地图、几何与四联动验证

这些是CARLA路线的功能与几何证据，不属于最后18组SUMO IV-B实验。

|检查项|已记录结果|作用与边界|
|---|---|---|
|坐标系转换|2,769个CARLA路点中，采用(x,−y,z)后2,748个落在导出路面，99.2416%；未翻转仅268|验证坐标约定；剩余21个不能据此称完全重合|
|大型网格适配|86,793个网格、11,996,577个三角形；合并为1对象，未做面简化|验证可加载及对象合并流程；不是IV-C性能基准|
|建筑遮挡|3,062对候选中1,447对直达受挡；选例LOS=1、blocked=0|验证静态遮挡查询，不是实测准确率|
|道路反射|10 m链路LOS时延33.356 ns，三条反射34.825/125.883/560.174 ns；深度1、10000采样|验证多路径返回；全concrete材料未标定|
|动态车槽位|20个预建槽位，空→车挡→移开，LOS为1→0→1|验证动态放置与缓存更新，不是标定车型|
|天线与车顶|1.5 m天线低于1.8 m代理车顶，1.8 m位于车顶边界，均出现端车自遮挡；1.85 m以上恢复LOS|发现端车自遮挡；动态分支改用2.0 m，条件不同于主IV-B|
|最终动态短跑|10秒、6辆观测车均移动≥1 m、ns-3退出0；802.11p 23 dBm、12 Mbps、100%装备|接口、运动与通信四联动；低面数车未校准、无Doppler|

动态短跑保存PRR=0.847491、时延0.18313 ms。静态20秒开/关Sionna的PRR为0.957114/0.965773，时延0.183076/0.182904 ms；它们不能视为实测精度对照。无有效路径时服务端返回300 dB损耗和100000 s时延占位，在23 dBm发射功率下对应−277 dBm接收功率；服务端与ns-3约10.9 dB的功率差异仍是无线校准限制，早期0或0.413636等调试结果不挑选为正式结论。

**历史版本差异：** 上述动态运行的保存日志记载天线2.0 m；当前`run-town06-sionna-dynamic.py`的`ANTENNA_OFFSET_M`却为1.5，文件说明仍写2.0，pilot写入summary的2.0也是硬编码。当前脚本不能直接保证重现当时2.0 m条件。重新运行前需在独立副本中核对/统一实际常量、启动日志和汇总元数据，不能只相信JSON中的高度字段。

原始证据：[静态Sionna开启CSV](./work/results/town06-4way-pilot-20s-metrics-20261102-170819/summary.csv)、[静态关闭CSV](./work/results/town06-4way-pilot-20s-metrics-nosionna-20261102-170125/summary.csv)、[UDP占位值核对](./work/results/town06-udp-check.json)、[坐标检查](./work/town06-sionna/town06-coordinate-check.json)、[网格转换](./work/town06-sionna/rf-compute/conversion-summary.json)、[网格合并](./work/town06-sionna/rf-merged/merge-summary.json)、[建筑遮挡](./work/results/town06-blockage-result.json)、[反射](./work/results/town06-road-reflections-result.json)、[动态槽位](./work/results/town06-dynamic-slots-result.json)、[天线检查](./work/results/town06-antenna-clearance-result.json)、[动态四联动汇总](./work/results/town06-4way-pilot-10s-metrics-dynamic-20261103-125810/run-summary.json)。

### 6.9 自定义场景演示结果

演示场景含120×50×20 m建筑、200×100 m环路和4车，发车间隔10秒。场景检查12项通过，故意平移500 m、无投影或悬空车身可被识别；服务端修复测试也检查了LOS、损耗和强制杀服后的恢复。

|旧演示配置|时长|DSRC / NR PRR|DSRC / NR时延（ms）|
|---|---:|---|---|
|A2|60秒|0.779817 / 1.000000|0.392281 / 12.6616|
|C|60秒|0.403670 / 0.958333|0.387790 / 20.7374|

证据在 [demo/runs](./work/custom-scene/demo/runs)。虽然有DONE，日志尾部还记录SUMO peer shutdown和malloc_consolidate警告；可说驱动判定完成、流程通过，不能写全栈无异常。共存性能使用修复前实现，表格仅保留为历史样本，不能当最终模型验证。

### 6.10 旧IV-B及旧18次传播诊断的定位

早期主实验为20车、50秒、最大3次交互、三个种子；另做过5次交互的B/C单种子检查。旧主报告曾记录NR PRR约A3 0.972、B 0.958、C 0.865，B/C成功接收DR约22.7%。它们是旧参数和旧共存代码下的结果，不与最终PRR表合并。

旧完整15组及5次单种子数据如下（只作版本历史）：

|旧批次/配置|LOS与共存条件|DSRC PRR|NR PRR|
|---|---|---:|---:|
|3次交互 A，3种子|统计LOS，无跨技术共存|94.1203%|97.4333%|
|3次交互 A2，3种子|统计LOS，旧共存|72.5416%|95.7450%|
|3次交互 A3，3种子|RT注入LOS，无跨技术共存|72.3514%|97.2190%|
|3次交互 B，3种子|RT注入LOS，解析传播、旧共存|61.3034%|95.7520%|
|3次交互 C，3种子|完整RT、旧共存|71.9619%|86.5398%|
|5次交互 B，仅种子1|RT注入LOS，解析传播、旧共存|59.8822%|95.6174%|
|5次交互 C，仅种子1|完整RT、旧共存|71.4811%|87.6960%|

原始日志分别位于 [旧3次交互15组](./work/ivb/runs/fix-d3-50s) 和 [旧5次交互2组](./work/ivb/runs/fix-d5-50s)。旧5次组的NR接收集合DR约22.1%，只来自种子1。A与A3的LOS来源不同，不能仅因都关闭共存就视为同一个基线。

后续旧18次诊断包含原20车50秒、六车空旷遮挡30秒、六车路侧反射30秒，各B/C×三个种子，仍用3次交互。旧原场景DSRC→NR严格覆盖仅1.88%—2.03%，干扰DR_all均值13.19%；NR→DSRC约16.07%，PSSCH的10 dB判断DR约7.81%。旧路侧反射NLOSv PSSCH有2,829个匹配、DR_all约16.00%。这些数值只说明诊断流程与当时的样本限制。

旧共存代码把一次物理发送重复注入同一异技术接收机，六车配置每候选可重复2次，20车常随同技术接收机数量放大。CSV事后去重只能修复计数，不能修复已影响SINR/接入/解码的物理干扰。旧A/A3关闭跨技术共存，不直接受此机制影响，但仍是不同参数版本，不能混入最终均值。350 dB宽捕获只作辅助诊断，不能混入正式120 dB实验；空NLOSv子集应N/A而不是0%。

证据：[旧重复注入核查](./work/ivb/dr/干扰重复注入核查.md)、[旧传播诊断完整汇总JSON](./work/ivb/dr/results/final-summary.json)、[旧18次详细表](./VaN3Twin补充DR与车辆遮挡实验结果.md)。为让本报告无需打开旧文档也能查数，第8.4节保留旧聚合指标全表，并统一注明“修复前”。

### 6.11 曲线图8：旧版分技术SINR分布（历史）

![修复前3次交互的分技术SINR](./work/ivb/runs/fix-d3-50s/sinr.png)

- **目的：** 保存早期LOS配置检查与模型分布对照过程；有助于解释为何后来增加传播层诊断。
- **坐标与面板：** 横轴成功收到包的SINR（dB），纵轴密度（1/dB）；左NR，右802.11p。蓝A3、橙B、绿C，定义与当时脚本一致。
- **条件与代码：** 20车、50秒、3次交互、种子1/2/3；[plot_sinr.py](./work/ivb/plot_sinr.py)，读取fix-d3-50s中rx.csv。
- **绘图方法：** 1 dB直方图后作3个bin移动平均；不同于最新2 dB未平滑图。图中平滑效果有绘图方法贡献。
- **结论与边界：** 仅可描述修复前观察到的双峰/分布变化。成功接收条件筛选与重复注入同时存在，不能作为最终高斯性、全体PHY候选或模型精度的证据。

### 6.12 曲线图9：旧版技术合并与交互次数对照（历史）

![修复前3次与5次交互的合并SINR](./work/ivb/runs/fix-d3-50s/sinr-pooled.png)

- **目的：** 保存初期检查最大交互次数变化时SINR分布是否改变的结果。
- **坐标与面板：** 横轴SINR（dB），纵轴密度；合并DSRC与NR成功包。左为3次交互三个种子，右为5次交互仅种子1。
- **曲线与代码：** 蓝A3、橙B、绿C；右图只有B/C，没有A3数据。[plot_sinr_pooled.py](./work/ivb/plot_sinr_pooled.py)调用旧平滑函数，输入fix-d3-50s和fix-d5-50s。
- **结论与边界：** 左右种子数与技术权重不同，旧共存实现又有缺陷，不能据此做交互次数的充分统计比较，也不能把右侧单种子5次实验当成本轮完整5次实验的替代。

### 6.13 曲线图10：旧空旷场景的车辆遮挡单链路（历史）

![旧空旷遮挡单链路PSSCH](./work/ivb/dr/results/blockage-final-seed1/paired-sinr-blockage.png)

- **目的：** 核对几何遮挡时序和匹配PHY候选的SINR，发现空旷场景中的无路径过滤问题。
- **坐标与面板：** 共用时间（s）；上图PSSCH SINR（dB），蓝B、橙C，10 dB虚线为二值判据；下图查询分类1=NLOSv，0=其他分类（含无遮挡或静态遮挡）。
- **条件与代码：** 6车、30秒、3次交互、种子1、120 dB过滤；链路veh1→veh3；由于该组没有匹配的NLOSv候选，脚本使用默认链路。[plot_diagnostics.py](./work/ivb/dr/plot_diagnostics.py)读取dr/runs/blockage-final的B/C日志。
- **结论与边界：** 上图只画B/C共同进入PHY缓冲且能匹配的候选，下图是几何查询，两者总体不相同。车辆遮挡导致无有效路径并被300 dB占位/120 dB门限过滤时，上图可能缺样；这不是“遮挡不影响SINR”或DR=0。数值仍受旧重复注入影响。

### 6.14 曲线图11：旧路侧反射场景的车辆遮挡单链路（历史）

![旧路侧反射遮挡单链路PSSCH](./work/ivb/dr/results/blockage-wall-seed1/paired-sinr-blockage.png)

- **目的：** 在直达被车挡住时加入可形成反射的环境，检查有效反射路径与候选SINR，避免只有空旷无路径样本。
- **坐标与曲线：** 与上图相同，上为时间—PSSCH SINR（蓝B、橙C、10 dB线），下为NLOSv二值查询。链路veh5→veh1。
- **条件与代码：** 6车、30秒、3次交互、种子1；位置阈值0.25 m。路侧墙位于y=45 m、长240 m、高8 m、车流环外；普通车高1.5 m/天线1.8 m，高车高3 m/天线3.3 m。使用同一[plot_diagnostics.py](./work/ivb/dr/plot_diagnostics.py)，输入dr/runs/blockage-wall。
- **结论与边界：** 展示局部链路的遮挡/反射诊断方法，不能代表全场链路或实测真值；不等于论文原城市场景，数值为修复前版本，不并入最新DR。

### 6.15 场景图与示意图的作用

以下是场景或模型示意，不是性能曲线，也不从图中读取PRR/DR。

![SUMO第16秒场景](./work/ivb/runs/sumo-shots/sumo-t16.png)

![SUMO第30秒场景](./work/ivb/runs/sumo-shots/sumo-t30.png)

![SUMO第49秒场景](./work/ivb/runs/sumo-shots/sumo-t49.png)

三个时间快照展示原20车道路与车辆位置变化，蓝NR、橙DSRC，用于理解运动和技术分组。它们来自已有SUMO截图记录，没有查到独立保存的截图生成脚本，故不编造来源；不能凭截图验证包接收或完整动态遮挡。

![Sionna静态场景斜视图](./work/ivb/runs/sionna-scene/scene-oblique.png)

![Sionna静态场景俯视图](./work/ivb/runs/sionna-scene/scene-top.png)

由 [render_scene.py](./work/ivb/render_scene.py)渲染，展示SionnaCircleScenario的静态建筑、地面和空间关系。待用车辆可隐藏于地下，不能用这两张静态图证明运行时车身摆放或车辆遮挡正确；应以逐时几何查询与状态快照为依据。

根目录 [image.png](./image.png) 和 [image-1.png](./image-1.png)用于说明模块包含和消息流程，不是实验数据。当前总报告第2节的文字链路给出了与最终主实验对应的模块作用。

## 7. 正确性检查、限制及论文对照

### 7.1 本轮已经通过的检查

- 18次正式运行均完成；12次B/C运行的每次物理发送→每个异技术接收机登记次数最多为1，重复注入为0。
- 物理派发接收机总体独立取自输入的20车/技术分组，不从日志中“出现过哪些接收机”倒推总体，避免漏记而自证通过。
- NR候选实际接收判决或跳过原因的未解释记录为0；未进入缓冲的信号没有被擅自列为解码失败。
- 两车/四车边界实验分别记录237/749个物理发送；没有同技术接收机时，跨技术派发仍然存在。
- A2/C短实验开启与关闭观测后，rx.csv和两种PRR文件逐字节相同；这个结论仅覆盖已测试条件。
- 16项分析测试全部通过，覆盖DR分母、空集、重复拒绝、逻辑标识与内容区分、进入/离场时间、接收车筛选、槽位标签交换与不完整绑定拒绝。
- A3/B/C的程序、运行库、补丁、场景资产、交通输入和运行时适配脚本哈希已核验；只允许预期的共存/LOS-only开关差异。
- 补丁幂等性、恢复及未知用户修改保护通过；最终图已检查12个面板的样本、空组和布局。

### 7.2 两个关键实现问题如何处理

**重复干扰注入。** 原跨技术派发置于同技术接收机遍历内，又在TxTracker中遍历异技术接收机，导致一次物理发送重复登记。最终代码将两个方向都移至物理发送入口，在各自信号/PPDU上只调用一次，并拒绝未登记NR设备。

**车辆标签与节点错位。** 预创建设备按数字车辆ID贴标签，实际节点按SUMO入场顺序分配，同技术车辆次序变化后诊断字符串会错位。首次完整汇总因此停止。分析现用nodes.csv恢复一一映射，再核验发送时间、消息ID、时长、唯一性和接收机总体；原始CSV未改。传播/注入使用设备与MobilityModel对象，标签字符串不参与物理计算。映射保存在每对summary.json中，没有通过放宽时间匹配掩盖该问题。

### 7.3 RT稳定性与本轮运行的性质

6次运行共发生9次RT进程恢复，详细配置见第4.3节。日志显示Dr.Jit/nanothread断言退出，代理重放最近位置并重新执行待处理RT请求，没有改用解析传播替代请求。恢复会清空RT缓存，可能改变3 m阈值内的位置应用状态及后续求解结果；RT配置种子仍固定42；因此这批结果是**含已记录自动恢复的完整运行**，不能称为18次全程无中断或逐比特可重放实验。并非9次运行失败。

### 7.4 与论文结果的对应关系

论文IV-B报告三配置NR PRR为97%/93%/84%，一般/频繁NLOSv的干扰DR为21.72%/34.69%，SINR判断DR为49.11%/60.18%，成功接收层NR DR为30.56%/18.43%；图7/8描述SINR分布，图9描述传播层DR。本文使用本地明确的总体、方向、分母与筛选，不能把这些论文数字与任何一个本地子集直接等同。

依据：[VaN3Twin论文v2，第IV-B节](https://arxiv.org/html/2505.14184v2)。

本轮原场景NR PRR顺序与论文描述一致，但并未达到完整数值一致。新的车辆遮挡变体、频繁组只选一辆车、应用内容可能不同、求解无有效路径以及RT恢复，都限制了更强的推断。SINR曲线并未做正态性检验，也不能根据拟合外观认定物理正确。

主要未完全对齐项包括：作者原始地图/车流/精细车身及频繁车辆筛选规则缺失；简化高车身模型和3.3 m天线是本地变体；NR解析V2V_Highway类及发送次数参数映射仍需解释；表中RSRP“21 dB”未无依据写入dBm感知门限；关闭感知时保留原参数；Wi-Fi−93 dBm与NR120 dB传播过滤不能混同；Sionna版本、CPU后端、采样和缓存设置并非完整复刻作者环境。目录中的seed1/2/3实际对应ns-3的RngRun运行编号；SUMO种子10、RT种子42保持固定，不宣称对交通和RT随机性的全面重复抽样。

新旧实验还同时改变频率、最大交互次数及NR发送次数。即使新旧PRR发生变化，也不能只归因为重复注入修复。没有相同输入下逐项开关的专门因果消融实验，也没有真实测量作为真值。

## 8. 完整统计附录与证据索引

### 8.1 最终全部传播层指标

以下完整列出final-summary.json的两组共68行聚合指标，包括正文未逐一展开的频繁链路、有效路径、同载荷SINR和实际解码。n为三个种子匹配事件数之和；种子DR为DR_all；N/A不作为0参与均值。默认SINR≥10 dB比较允许载荷不同，`sinr_decodability_same_payload`才要求其指纹相同。

子集：`all`全部已配对事件；`NLOSv`按当前C事件几何分类；`frequent_links`按预选链路；`frequent_receivers`按预选接收车；`valid_paths`要求C有有效RT路径；`NLOSv_valid_paths`取两者交集；`same_application_payload`应用字节一致；`same_psdu`完整Wi-Fi封装指纹一致。

#### 原20车城市场景（native-d5）

|指标|方向/信道|子集|n|种子1 DR_all|种子2|种子3|DR_all均值|DR_union均值|
|---|---|---|---|---|---|---|---|---|
|interferer_detection|DSRC-to-NR|all|1494|16.60%|19.88%|6.46%|14.31%|16.59%|
|interferer_detection|DSRC-to-NR|NLOSv|0|N/A|N/A|N/A|N/A|N/A|
|interferer_detection|DSRC-to-NR|frequent_links|0|N/A|N/A|N/A|N/A|N/A|
|interferer_detection|DSRC-to-NR|frequent_receivers|0|N/A|N/A|N/A|N/A|N/A|
|interferer_detection|DSRC-to-NR|valid_paths|1263|18.75%|20.98%|7.89%|15.87%|16.04%|
|interferer_detection|DSRC-to-NR|NLOSv_valid_paths|0|N/A|N/A|N/A|N/A|N/A|
|interferer_detection|NR-to-DSRC|all|472288|14.57%|14.59%|14.81%|14.66%|15.18%|
|interferer_detection|NR-to-DSRC|NLOSv|0|N/A|N/A|N/A|N/A|N/A|
|interferer_detection|NR-to-DSRC|frequent_links|0|N/A|N/A|N/A|N/A|N/A|
|interferer_detection|NR-to-DSRC|frequent_receivers|0|N/A|N/A|N/A|N/A|N/A|
|interferer_detection|NR-to-DSRC|valid_paths|393222|1.39%|1.49%|1.31%|1.40%|1.40%|
|interferer_detection|NR-to-DSRC|NLOSv_valid_paths|0|N/A|N/A|N/A|N/A|N/A|
|sinr_decodability|PSCCH|all|78773|3.57%|7.64%|7.22%|6.15%|6.32%|
|sinr_decodability|PSCCH|NLOSv|0|N/A|N/A|N/A|N/A|N/A|
|sinr_decodability|PSCCH|frequent_links|0|N/A|N/A|N/A|N/A|N/A|
|sinr_decodability|PSCCH|frequent_receivers|0|N/A|N/A|N/A|N/A|N/A|
|sinr_decodability|PSCCH|valid_paths|78773|3.57%|7.64%|7.22%|6.15%|6.32%|
|sinr_decodability|PSCCH|NLOSv_valid_paths|0|N/A|N/A|N/A|N/A|N/A|
|sinr_decodability|PSSCH|all|235346|4.38%|7.50%|7.18%|6.36%|6.60%|
|sinr_decodability|PSSCH|NLOSv|0|N/A|N/A|N/A|N/A|N/A|
|sinr_decodability|PSSCH|frequent_links|0|N/A|N/A|N/A|N/A|N/A|
|sinr_decodability|PSSCH|frequent_receivers|0|N/A|N/A|N/A|N/A|N/A|
|sinr_decodability|PSSCH|valid_paths|235346|4.38%|7.50%|7.18%|6.36%|6.60%|
|sinr_decodability|PSSCH|NLOSv_valid_paths|0|N/A|N/A|N/A|N/A|N/A|
|actual_decoding|PSCCH|all|78773|1.12%|1.78%|1.60%|1.50%|1.52%|
|sinr_decodability_same_payload|PSCCH|all|78773|3.57%|7.64%|7.22%|6.15%|6.32%|
|actual_decoding|PSSCH|all|297|0.00%|1.21%|0.00%|0.40%|1.28%|
|sinr_decodability_same_payload|PSSCH|all|297|2.70%|13.33%|0.00%|5.35%|5.46%|
|message_interferer_detection|DSRC-to-NR|all|132428|16.29%|16.42%|16.33%|16.35%|19.83%|
|message_interferer_detection|DSRC-to-NR|NLOSv|0|N/A|N/A|N/A|N/A|N/A|
|message_interferer_detection|DSRC-to-NR|frequent_links|0|N/A|N/A|N/A|N/A|N/A|
|message_interferer_detection|DSRC-to-NR|frequent_receivers|0|N/A|N/A|N/A|N/A|N/A|
|message_interferer_detection|DSRC-to-NR|same_application_payload|97060|15.73%|16.70%|16.12%|16.18%|19.76%|
|message_interferer_detection|DSRC-to-NR|same_psdu|0|N/A|N/A|N/A|N/A|N/A|

#### 20车城市混合车流与车辆遮挡场景（urban-nlosv-d5）

|指标|方向/信道|子集|n|种子1 DR_all|种子2|种子3|DR_all均值|DR_union均值|
|---|---|---|---|---|---|---|---|---|
|interferer_detection|DSRC-to-NR|all|1139|9.93%|15.86%|8.75%|11.51%|15.20%|
|interferer_detection|DSRC-to-NR|NLOSv|35|15.00%|38.46%|50.00%|34.49%|68.52%|
|interferer_detection|DSRC-to-NR|frequent_links|202|2.86%|6.78%|2.74%|4.13%|5.40%|
|interferer_detection|DSRC-to-NR|frequent_receivers|97|5.00%|8.00%|6.25%|6.42%|8.25%|
|interferer_detection|DSRC-to-NR|valid_paths|785|5.25%|6.31%|1.57%|4.38%|4.50%|
|interferer_detection|DSRC-to-NR|NLOSv_valid_paths|14|33.33%|42.86%|100.00%|58.73%|60.95%|
|interferer_detection|NR-to-DSRC|all|466855|29.05%|29.02%|28.72%|28.93%|30.17%|
|interferer_detection|NR-to-DSRC|NLOSv|24359|56.16%|57.75%|58.13%|57.35%|58.53%|
|interferer_detection|NR-to-DSRC|frequent_links|90435|25.20%|26.57%|24.11%|25.29%|27.32%|
|interferer_detection|NR-to-DSRC|frequent_receivers|0|N/A|N/A|N/A|N/A|N/A|
|interferer_detection|NR-to-DSRC|valid_paths|325850|3.92%|3.94%|3.98%|3.95%|3.95%|
|interferer_detection|NR-to-DSRC|NLOSv_valid_paths|10399|5.12%|4.88%|4.25%|4.75%|4.75%|
|sinr_decodability|PSCCH|all|58353|2.62%|3.44%|3.01%|3.02%|3.09%|
|sinr_decodability|PSCCH|NLOSv|2438|20.29%|23.83%|20.41%|21.51%|22.40%|
|sinr_decodability|PSCCH|frequent_links|12116|5.25%|5.22%|5.21%|5.22%|5.38%|
|sinr_decodability|PSCCH|frequent_receivers|5762|3.26%|4.86%|4.50%|4.21%|4.32%|
|sinr_decodability|PSCCH|valid_paths|58353|2.62%|3.44%|3.01%|3.02%|3.09%|
|sinr_decodability|PSCCH|NLOSv_valid_paths|2438|20.29%|23.83%|20.41%|21.51%|22.40%|
|sinr_decodability|PSSCH|all|174080|2.97%|3.59%|3.24%|3.27%|3.36%|
|sinr_decodability|PSSCH|NLOSv|7267|20.23%|25.05%|21.54%|22.28%|23.13%|
|sinr_decodability|PSSCH|frequent_links|36066|4.68%|5.79%|5.14%|5.20%|5.36%|
|sinr_decodability|PSSCH|frequent_receivers|17191|3.67%|5.32%|4.79%|4.59%|4.73%|
|sinr_decodability|PSSCH|valid_paths|174080|2.97%|3.59%|3.24%|3.27%|3.36%|
|sinr_decodability|PSSCH|NLOSv_valid_paths|7267|20.23%|25.05%|21.54%|22.28%|23.13%|
|actual_decoding|PSCCH|all|58353|0.83%|1.27%|0.88%|0.99%|1.00%|
|sinr_decodability_same_payload|PSCCH|all|58353|2.62%|3.44%|3.01%|3.02%|3.09%|
|actual_decoding|PSSCH|all|15|0.00%|N/A|N/A|0.00%|0.00%|
|sinr_decodability_same_payload|PSSCH|all|15|0.00%|N/A|N/A|0.00%|0.00%|
|message_interferer_detection|DSRC-to-NR|all|131075|8.71%|8.75%|9.01%|8.82%|12.73%|
|message_interferer_detection|DSRC-to-NR|NLOSv|6282|42.95%|44.22%|44.10%|43.75%|74.66%|
|message_interferer_detection|DSRC-to-NR|frequent_links|22001|9.65%|9.82%|10.02%|9.83%|13.94%|
|message_interferer_detection|DSRC-to-NR|frequent_receivers|12444|11.56%|11.33%|11.11%|11.33%|14.95%|
|message_interferer_detection|DSRC-to-NR|same_application_payload|99676|8.81%|8.64%|9.32%|8.92%|12.94%|
|message_interferer_detection|DSRC-to-NR|same_psdu|0|N/A|N/A|N/A|N/A|N/A|

### 8.2 逐种子数据与原始证据

每个配对目录包含summary.json、strict-metrics.csv、blockage_intervals.csv、blockage_links.csv及逐对结果。遮挡区段记录的是离散查询的首次/末次观察与相邻清晰查询边界，不擅自给出精确的连续遮挡起止时刻。

|场景|种子|统计|指标|遮挡|B运行|C运行|
|---|---|---|---|---|---|---|
|native-d5|1|[完整JSON](./work/ivb/ivb-fixed/results/native-d5-seed1/summary.json)|[严格指标CSV](./work/ivb/ivb-fixed/results/native-d5-seed1/strict-metrics.csv)|[遮挡区段CSV](./work/ivb/ivb-fixed/results/native-d5-seed1/blockage_intervals.csv)|[原始B](./work/ivb/ivb-fixed/runs/native-d5/B-seed1)|[原始C](./work/ivb/ivb-fixed/runs/native-d5/C-seed1)|
|native-d5|2|[完整JSON](./work/ivb/ivb-fixed/results/native-d5-seed2/summary.json)|[严格指标CSV](./work/ivb/ivb-fixed/results/native-d5-seed2/strict-metrics.csv)|[遮挡区段CSV](./work/ivb/ivb-fixed/results/native-d5-seed2/blockage_intervals.csv)|[原始B](./work/ivb/ivb-fixed/runs/native-d5/B-seed2)|[原始C](./work/ivb/ivb-fixed/runs/native-d5/C-seed2)|
|native-d5|3|[完整JSON](./work/ivb/ivb-fixed/results/native-d5-seed3/summary.json)|[严格指标CSV](./work/ivb/ivb-fixed/results/native-d5-seed3/strict-metrics.csv)|[遮挡区段CSV](./work/ivb/ivb-fixed/results/native-d5-seed3/blockage_intervals.csv)|[原始B](./work/ivb/ivb-fixed/runs/native-d5/B-seed3)|[原始C](./work/ivb/ivb-fixed/runs/native-d5/C-seed3)|
|urban-nlosv-d5|1|[完整JSON](./work/ivb/ivb-fixed/results/urban-nlosv-d5-seed1/summary.json)|[严格指标CSV](./work/ivb/ivb-fixed/results/urban-nlosv-d5-seed1/strict-metrics.csv)|[遮挡区段CSV](./work/ivb/ivb-fixed/results/urban-nlosv-d5-seed1/blockage_intervals.csv)|[原始B](./work/ivb/ivb-fixed/runs/urban-nlosv-d5/B-seed1)|[原始C](./work/ivb/ivb-fixed/runs/urban-nlosv-d5/C-seed1)|
|urban-nlosv-d5|2|[完整JSON](./work/ivb/ivb-fixed/results/urban-nlosv-d5-seed2/summary.json)|[严格指标CSV](./work/ivb/ivb-fixed/results/urban-nlosv-d5-seed2/strict-metrics.csv)|[遮挡区段CSV](./work/ivb/ivb-fixed/results/urban-nlosv-d5-seed2/blockage_intervals.csv)|[原始B](./work/ivb/ivb-fixed/runs/urban-nlosv-d5/B-seed2)|[原始C](./work/ivb/ivb-fixed/runs/urban-nlosv-d5/C-seed2)|
|urban-nlosv-d5|3|[完整JSON](./work/ivb/ivb-fixed/results/urban-nlosv-d5-seed3/summary.json)|[严格指标CSV](./work/ivb/ivb-fixed/results/urban-nlosv-d5-seed3/strict-metrics.csv)|[遮挡区段CSV](./work/ivb/ivb-fixed/results/urban-nlosv-d5-seed3/blockage_intervals.csv)|[原始B](./work/ivb/ivb-fixed/runs/urban-nlosv-d5/B-seed3)|[原始C](./work/ivb/ivb-fixed/runs/urban-nlosv-d5/C-seed3)|

|证据或代码|入口|用途|
|---|---|---|
|最终核验|[final-verification.json](./work/ivb/ivb-fixed/results/final-verification.json)|18次运行、6对B/C、元数据一致性、分析版本哈希|
|完整聚合|[final-summary.json](./work/ivb/ivb-fixed/results/final-summary.json)|本报告68行传播层指标来源|
|RT恢复|[runtime-recovery.json](./work/ivb/ivb-fixed/results/runtime-recovery.json)|逐组恢复次数和原始事件|
|分析测试|[analysis-tests.json](./work/ivb/ivb-fixed/results/analysis-tests.json)|16项测试|
|边界实验|[edge-tests.json](./work/ivb/ivb-fixed/results/edge-tests.json)|两车和四车派发|
|A2/C观测开关|[A2](./work/ivb/ivb-fixed/results/observation-A2.json)；[C](./work/ivb/ivb-fixed/results/observation-C.json)|短运行逐字节对照|
|补丁恢复|[restore-tests.json](./work/ivb/ivb-fixed/results/restore-tests.json)|幂等、恢复和未知修改保护|
|图表检查|[plot-qa.json](./work/ivb/ivb-fixed/results/plot-qa.json)|最终图与空组面板检查|
|派发和消息分析|[analyze_fixed.py](./work/ivb/ivb-fixed/analyze_fixed.py)|物理审计、消息匹配和应用内容指纹|
|严格事件分析|[analyze_diagnostics.py](./work/ivb/ivb-fixed/analyze_diagnostics.py)|槽位修正、活跃期、几何、PHY和DR|
|正式分布图|[plot_fixed.py](./work/ivb/ivb-fixed/plot_fixed.py)|2 dB原始密度及三类总体|
|源码参考副本|[source-reference/manifest.json](./work/ivb/ivb-fixed/source-reference/manifest.json)|55个核心源码，关键修改文件和正式补丁清单校验一致|
|详细手动步骤|[手动复现指南](./VaN3Twin完整手动复现指南与源码说明.md)|独立新目录运行、分析与逐文件源码说明|

### 8.3 历史文档与适用顺序

本文是整理后的统一结果入口，最终18次修正版实验优先于旧结果。历史记录不删除，便于追溯已发现问题及环境建设过程。

- [VaN3Twin第IV-B节修正版实验结果.md](./VaN3Twin第IV-B节修正版实验结果.md)

- [VaN3Twin第IV-B节修正与5次交互复现记录.md](./VaN3Twin第IV-B节修正与5次交互复现记录.md)

- [VaN3Twin补充DR与车辆遮挡实验结果.md](./VaN3Twin补充DR与车辆遮挡实验结果.md)

- [VaN3Twin后续DR与车辆遮挡补做操作记录.md](./VaN3Twin后续DR与车辆遮挡补做操作记录.md)

- [VaN3Twin近期工作汇报.md](./VaN3Twin近期工作汇报.md)

- [VaN3Twin复现记录与组会汇报.md](./VaN3Twin复现记录与组会汇报.md)

- [VaN3Twin自定义场景与车辆导入指南.md](./VaN3Twin自定义场景与车辆导入指南.md)

- [VaN3Twin模块.md](./VaN3Twin模块.md)

### 8.4 修复前旧传播层聚合指标（历史诊断，非最终物理结果）

这里保留旧18次运行的全部聚合行，便于复查诊断进程。所有行使用修复前共存实现；即使对日志去重，也不能消除仿真时的重复干扰，禁止与第8.1节混合计算。种子值列表只列有样本的种子，空子集保留N/A。

|旧场景|指标|方向/信道|子集|匹配总数|各有效种子DR_all|DR_all均值|DR_union均值|
|---|---|---|---|---|---|---|---|
|main-final-50s|interferer_detection|DSRC-to-NR|all|2673|13.33% / 9.64% / 16.59%|13.19%|16.11%|
|main-final-50s|interferer_detection|DSRC-to-NR|NLOSv|0|N/A|N/A|N/A|
|main-final-50s|interferer_detection|DSRC-to-NR|frequent_links|0|N/A|N/A|N/A|
|main-final-50s|interferer_detection|NR-to-DSRC|all|825037|16.19% / 15.95% / 16.07%|16.07%|16.71%|
|main-final-50s|interferer_detection|NR-to-DSRC|NLOSv|0|N/A|N/A|N/A|
|main-final-50s|interferer_detection|NR-to-DSRC|frequent_links|0|N/A|N/A|N/A|
|main-final-50s|sinr_decodability|PSCCH|all|154061|5.99% / 6.30% / 8.71%|7.00%|7.30%|
|main-final-50s|sinr_decodability|PSCCH|NLOSv|0|N/A|N/A|N/A|
|main-final-50s|sinr_decodability|PSCCH|frequent_links|0|N/A|N/A|N/A|
|main-final-50s|sinr_decodability|PSSCH|all|382451|6.84% / 7.05% / 9.54%|7.81%|8.25%|
|main-final-50s|sinr_decodability|PSSCH|NLOSv|0|N/A|N/A|N/A|
|main-final-50s|sinr_decodability|PSSCH|frequent_links|0|N/A|N/A|N/A|
|main-final-50s|actual_decoding|PSCCH|all|154061|2.15% / 2.18% / 2.31%|2.21%|2.27%|
|main-final-50s|sinr_decodability_same_payload|PSCCH|all|154061|5.99% / 6.30% / 8.71%|7.00%|7.30%|
|main-final-50s|actual_decoding|PSSCH|all|313|0.00% / 0.00%|0.00%|0.00%|
|main-final-50s|sinr_decodability_same_payload|PSSCH|all|392|2.53% / 4.64%|3.58%|3.60%|
|blockage-final|interferer_detection|DSRC-to-NR|all|1422|0.23% / 0.00% / 0.00%|0.08%|0.08%|
|blockage-final|interferer_detection|DSRC-to-NR|NLOSv|42|0.00% / 0.00%|0.00%|N/A|
|blockage-final|interferer_detection|DSRC-to-NR|frequent_links|449|0.62% / 0.00% / 0.00%|0.21%|0.21%|
|blockage-final|interferer_detection|NR-to-DSRC|all|63435|2.91% / 3.17% / 3.16%|3.08%|3.08%|
|blockage-final|interferer_detection|NR-to-DSRC|NLOSv|1957|100.00% / 100.00% / 100.00%|100.00%|100.00%|
|blockage-final|interferer_detection|NR-to-DSRC|frequent_links|14541|12.92% / 13.79% / 13.63%|13.45%|13.45%|
|blockage-final|sinr_decodability|PSCCH|all|11422|1.45% / 0.57% / 0.69%|0.90%|0.92%|
|blockage-final|sinr_decodability|PSCCH|NLOSv|0|N/A|N/A|N/A|
|blockage-final|sinr_decodability|PSCCH|frequent_links|7317|1.89% / 0.74% / 0.08%|0.90%|0.92%|
|blockage-final|sinr_decodability|PSSCH|all|28379|1.19% / 0.53% / 0.37%|0.70%|0.71%|
|blockage-final|sinr_decodability|PSSCH|NLOSv|0|N/A|N/A|N/A|
|blockage-final|sinr_decodability|PSSCH|frequent_links|18115|1.18% / 0.46% / 0.13%|0.59%|0.60%|
|blockage-final|actual_decoding|PSCCH|all|11422|1.64% / 1.43% / 0.51%|1.19%|1.21%|
|blockage-final|sinr_decodability_same_payload|PSCCH|all|11422|1.45% / 0.57% / 0.69%|0.90%|0.92%|
|blockage-final|actual_decoding|PSSCH|all|0|N/A|N/A|N/A|
|blockage-final|sinr_decodability_same_payload|PSSCH|all|0|N/A|N/A|N/A|
|blockage-wall|interferer_detection|DSRC-to-NR|all|909|0.00% / 3.01% / 1.99%|1.67%|1.67%|
|blockage-wall|interferer_detection|DSRC-to-NR|NLOSv|18|100.00% / 100.00%|100.00%|100.00%|
|blockage-wall|interferer_detection|DSRC-to-NR|frequent_links|274|0.00% / 11.57% / 6.56%|6.04%|6.04%|
|blockage-wall|interferer_detection|DSRC-to-NR|valid_paths|909|0.00% / 3.01% / 1.99%|1.67%|1.67%|
|blockage-wall|interferer_detection|DSRC-to-NR|NLOSv_valid_paths|18|100.00% / 100.00%|100.00%|100.00%|
|blockage-wall|interferer_detection|NR-to-DSRC|all|66555|0.00% / 0.00% / 0.00%|0.00%|0.00%|
|blockage-wall|interferer_detection|NR-to-DSRC|NLOSv|2997|0.00% / 0.00% / 0.00%|0.00%|0.00%|
|blockage-wall|interferer_detection|NR-to-DSRC|frequent_links|22185|0.00% / 0.00% / 0.00%|0.00%|0.00%|
|blockage-wall|interferer_detection|NR-to-DSRC|valid_paths|66555|0.00% / 0.00% / 0.00%|0.00%|0.00%|
|blockage-wall|interferer_detection|NR-to-DSRC|NLOSv_valid_paths|2997|0.00% / 0.00% / 0.00%|0.00%|0.00%|
|blockage-wall|sinr_decodability|PSCCH|all|12576|1.97% / 2.34% / 1.87%|2.06%|2.11%|
|blockage-wall|sinr_decodability|PSCCH|NLOSv|1154|14.25% / 16.54% / 16.16%|15.65%|15.83%|
|blockage-wall|sinr_decodability|PSCCH|frequent_links|8471|2.69% / 3.00% / 2.28%|2.66%|2.72%|
|blockage-wall|sinr_decodability|PSCCH|valid_paths|12576|1.97% / 2.34% / 1.87%|2.06%|2.11%|
|blockage-wall|sinr_decodability|PSCCH|NLOSv_valid_paths|1154|14.25% / 16.54% / 16.16%|15.65%|15.83%|
|blockage-wall|sinr_decodability|PSSCH|all|31208|2.19% / 2.21% / 2.37%|2.26%|2.30%|
|blockage-wall|sinr_decodability|PSSCH|NLOSv|2829|17.04% / 15.04% / 15.93%|16.00%|16.27%|
|blockage-wall|sinr_decodability|PSSCH|frequent_links|20944|2.78% / 2.30% / 2.17%|2.42%|2.47%|
|blockage-wall|sinr_decodability|PSSCH|valid_paths|31208|2.19% / 2.21% / 2.37%|2.26%|2.30%|
|blockage-wall|sinr_decodability|PSSCH|NLOSv_valid_paths|2829|17.04% / 15.04% / 15.93%|16.00%|16.27%|
|blockage-wall|actual_decoding|PSCCH|all|12576|1.49% / 1.28% / 0.60%|1.12%|1.14%|
|blockage-wall|sinr_decodability_same_payload|PSCCH|all|12576|1.97% / 2.34% / 1.87%|2.06%|2.11%|
|blockage-wall|actual_decoding|PSSCH|all|0|N/A|N/A|N/A|
|blockage-wall|sinr_decodability_same_payload|PSSCH|all|0|N/A|N/A|N/A|
