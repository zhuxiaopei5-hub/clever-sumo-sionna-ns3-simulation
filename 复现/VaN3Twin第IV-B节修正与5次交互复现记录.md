# VaN3Twin 第 IV-B 节修正与5次交互复现记录

本轮接续2026-11-14的补充诊断，落实重复干扰注入修复、消息事件配对、5次交互与车辆遮挡统计。旧18次运行保留在 `work/ivb/dr/`，本轮单独使用 `work/ivb/ivb-fixed/`。

<!-- REVISION_STATUS_START -->
**已完成：** 两份20车场景、A3/B/C各3个种子，共18次50秒正式运行，最大5次交互。12次B/C运行全部通过每次物理发送只派发一次的审计，未解释接收候选为0。原场景DSRC→NR按消息标识的匹配覆盖率种子/配置均值为97.56%。

[最终结果、覆盖率、时间偏移、遮挡分组与分布图](VaN3Twin第IV-B节修正版实验结果.md)。
<!-- REVISION_STATUS_END -->

## 1. 重复干扰注入修复

原共存代码在同技术接收机遍历中调用跨技术派发，派发函数内部又遍历全部异技术接收机，因此同一物理发送可能多次计入同一个接收机。

- `YansWifiChannel::Send()`：将 `AddInterferenceFrom11p()` 移至物理发送入口，每个PPDU调用一次。
- `MultiModelSpectrumChannel::StartTx()`：将 `AddInterferenceFromCV2X()` 移至接收机遍历和传播过滤之前，每个信号调用一次。
- `TxTracker::AddInterferenceFromCV2X()`：只接受已登记的NR发送设备。
- `dispatch.csv` 逐次记录物理发送；每条 `interference.csv` 候选关联一个物理发送标识。新分析遇到重复注入直接报错，不能靠统计去重掩盖模型错误。

边界验证已实际执行：每种技术仅一辆车、没有同技术接收机时，跨技术派发仍存在；增加至每种技术两辆车后，每次发送对每个异技术接收机仍只有一条候选。证据见 `work/ivb/ivb-fixed/results/edge-tests.json`。

## 2. 消息匹配与内容校验

在CAM/CPM生成处给ns-3 Packet附加观测标签：发送站ID、消息类型、生成时刻（纳秒）。它是仿真内部的PacketTag，不写入报文字节，不调用随机数。Wi-Fi实际发送时读取标签，并为同一消息的重复物理发送记录尝试序号。

DSRC→NR使用 `(发送车, 接收车, 消息生成标识, 尝试序号)` 配对，保留双方各自实际发送时间。配对数是“消息发送×接收机”的候选事件数，同一广播消息可对应多个接收机，不解释成独立消息总数。重复或歧义标识会报错。继续保留旧的严格发送时刻配对，分别报告：

1. 全部活跃候选的消息匹配率，以及缺失标签、单边消息数量。
2. 生成端应用报文的内容指纹一致数量。
3. 包含链路层头部的完整PSDU指纹一致数量。
4. 发送时间差的中位数、P95、最大值及严格同时间的事件数。

**解释边界：** 同一逻辑消息的发送时刻仍可能不同，因此该配对包含接入时序变化。它不等同于在同一个冻结时刻只替换传播模型的反事实比较。应用报文相同和完整PSDU相同分别统计。

8秒初步验证中，B/C的449个活跃DSRC→NR候选全部按消息标识匹配；严格同时刻只有45个。该数字只验证机制，不能代替50秒正式结果。

## 3. 参数对齐及保留的歧义

依据：[论文表 I、第 IV-B 节、表 III/IV、图7—9](https://arxiv.org/html/2505.14184v2)。

|项目|本轮设置|说明|
|---|---|---|
|车辆与技术分组|20辆，10辆802.11p、10辆NR-V2X|与IV-B的规模对应|
|最大射线交互|5|替代旧主实验的3|
|载频|两种技术和RT统一5.9 GHz|论文表I写5.89 GHz，IV-B表III/IV写5.9 GHz；采用IV-B共信道值并记录歧义|
|带宽|10 MHz|实际Wi-Fi频率和带宽在运行时检查|
|发射功率与Wi-Fi灵敏度|30 dBm / −93 dBm|NR另保留原120 dB传播过滤上限；不能把这两种门限视为同一个参数|
|NR numerology / MCS|2 / 14|与表III对应|
|NR PSSCH最大发送次数|3|显式设置 `SlMaxTxTransNumPssch=3`；同时保留最大预留资源数3，避免混淆两个参数|
|NR预留周期|20 ms|与表III对应|
|802.11p速率|3 Mbit/s|与表IV对应|
|SINR二值判据|10 dB|实际解码结果单独统计|
|RT交互/天线|镜面反射、漫反射、折射；各向同性、垂直极化|由服务启动配置确认|
|普通车天线|1.8 m|城市混合车流中的高车身车辆使用3.3 m车顶天线，单独记录|
|RT位置缓存阈值|3 m|本轮明确指定；论文未给出对应阈值|
|运行长度和重复|50秒，ns-3种子1、2、3|SUMO种子固定10；并非三个不同交通场景|
|射线采样|每源10000采样、最多10000路径|沿用仓库整数参数；论文未公开相应数值|

论文表III中PSSCH RSRP阈值的“21 dB”与程序的dBm参数不能无依据直接等同。本轮保持随机资源选择、关闭感知，记录程序的 `SlThresPsschRsrp=-128 dBm`；不将这个未启用的感知门限改成正21 dBm。此处仍是需要说明的论文参数歧义。 NR的信道场景枚举仍沿用仓库示例的 `V2V_Highway`，由NrHelper映射至对应的3GPP V2V传播模型；论文的城市场景文字和标准引用不能唯一确定其实际C++模型类。本轮将此列为未完全对齐项，没有据此宣称全部PHY条件一致。

## 4. 两份20车城市场景

`native-d5` 保留仓库原城市场景，便于与旧3次交互记录对照。`urban-nlosv-d5` 使用相同静态几何和道路拓扑，增加明确设计的混合车流：ID 2、8、14、20为7 m×2.4 m×3 m的高车身车辆，其余为5 m×1.8 m×1.5 m普通车；保持10辆802.11p与10辆NR-V2X。车辆ID选择在看新结果之前固定。

混合车流场景的静态材料统一为混凝土，车身为简化的金属长方体，并非作者的精细车型网格。SUMO车辆尺寸与RT网格尺寸对应；SUMO位置是车头中心，车身网格向后平移半个车长，天线仍位于车头上方的相同通信节点坐标。高车身车辆的网格中心1.5 m、天线3.3 m；普通车网格中心0.75 m、天线1.8 m。

这是按已公开条件构建的城市场景变体，**不声称它就是论文未完全公开的原地图、车流和车辆尺寸组合**。两场景分别统计，不混算均值。

## 5. 遮挡分组

几何分类沿用实际三角网格的直达线段相交检查，静态遮挡优先；仅被第三方车辆阻挡时记为NLOSv。分别保留：

- `NLOSv`：当前事件发生车辆遮挡。
- `frequent_links`：同一有向链路至少两段NLOSv观测、至少10%的查询被车辆遮挡，纳入该链路全部事件。
- `frequent_receivers`：按接收车辆汇总同技术链路，至少两段NLOSv观测、至少10%的查询被车辆遮挡，纳入发往这些接收车辆的全部事件。这一分组更接近论文“频繁发生NLOSv的车辆子集”的描述。

论文没有公布“频繁”的完整筛选规则，因此本轮显式定义规则，并报告5%、10%、20%查询占比阈值下的车辆集合。查询占比不解释成时间占比；没有有效射线路径的300 dB占位值和有效路径子集分别报告。

## 6. 执行和校验命令

以下以已完成上一轮诊断补丁的容器为前提。若从较早源码重建，先应用 `work/ivb/dr/patch_diagnostics.py`，再应用本轮 `patch_fixed.py`；本轮恢复命令只恢复到上一轮诊断版本。

在项目目录执行：

```bash
podman exec van3twin-ivb python3 /workspace/ivb/ivb-fixed/patch_fixed.py /home/sim/VaN3Twin/ns-3-dev
podman exec van3twin-ivb cmake --build cmake-cache --target v2v-coexistence-80211p-nrv2x -j 3
```

三个容器分别编译同一版本。补丁先校验全部文件并保存备份；旧已验证补丁版本可升级，未知修改会阻止覆盖。

三个容器各负责一种配置，同一容器内顺序执行；总共两场景×三配置×三个种子，18次正式运行：

```bash
podman exec van3twin-ivb python3 /workspace/ivb/ivb-fixed/run_matrix.py B
podman exec van3twin-ivb-c python3 /workspace/ivb/ivb-fixed/run_matrix.py C
podman exec van3twin-ivb-b python3 /workspace/ivb/ivb-fixed/run_matrix.py A3
```

A3是注入RT的LOS判断、关闭共存模块的基线；B启用共存模块、使用解析传播模型；C启用共存模块、使用RT传播参数。

配对分析例子：

```bash
python3 work/ivb/ivb-fixed/analyze_fixed.py work/ivb/ivb-fixed/runs/native-d5/B-seed1 work/ivb/ivb-fixed/runs/native-d5/C-seed1 --output work/ivb/ivb-fixed/results/native-d5-seed1
```

每次运行保存源码补丁清单、程序和运行库SHA-256、诊断脚本SHA-256、SUMO输入、全部场景网格及配置校验值。B/C参数或资产不一致时分析停止。

源码恢复到本轮修复之前的诊断版本（仅在无实验运行时执行，再重新编译）：

```bash
podman exec van3twin-ivb python3 /workspace/ivb/ivb-fixed/patch_fixed.py /home/sim/VaN3Twin/ns-3-dev --restore
```

## 7. 当前验证证据

- 两车与四车边界实验通过：每个物理发送与异技术接收机组合只派发一次。
- A2及C组的观测开关对照通过：`rx.csv`、`prr_11p.csv`、`prr_nrv2x.csv`逐字节一致。这只覆盖已测试条件。
- 消息配对测试通过：发送时刻偏移仍匹配正确消息；不同生成标识不合并；重复注入和歧义尝试标识会被拒绝；内容不同的消息不记为相同内容。
- 城市几何验证采样43份已有交通状态，NR链路中观察到109次车辆遮挡分类；车身落地高度误差为0，合并后的静态对象材料确认为混凝土。这是离线几何验证，不是正式无线性能结果。
- 最终短配对中449个候选事件的消息配对，其应用内容指纹全部一致；完整PSDU指纹一致数为0，两个口径分别报告。
- 完整运行的结果、覆盖和最终核验见本文开头链接的修正版实验结果；短测试只用于机制验证。

## 8. 后台进度和自动汇总

```bash
python3 work/ivb/ivb-fixed/status.py
python3 work/ivb/ivb-fixed/finalize_fixed.py --watch
```

汇总程序在18次运行完成后逐对执行物理派发审计、消息配对、接收候选解释检查，核验A3/B/C参数，生成SINR分布图和最终结果Markdown。容器内已另行启动 `plot_when_done.py` 等待器，使用现有Matplotlib环境生成图表；宿主机汇总器等待 `PLOTS_DONE` 后写入最终文档。重建这条自动处理链路时，还需执行：

```bash
podman exec van3twin-ivb-b /home/sim/venvs/sionna101/bin/python /workspace/ivb/ivb-fixed/plot_when_done.py
```

逐种子结果、进度和最终核验记录分别保存在 `results/`、`results/progress.json` 和 `results/final-verification.json`。

## 9. 2026-11-15 完整运行后的分析修正

18次正式仿真全部跑完。首次自动汇总因车辆标签与物理发送不一致停止，因此仿真完成时间与最终报告完成时间不同。

定位发现：示例程序的 `txTrackerSetup()` 按车辆编号把预分配设备存入车辆标签表，而启动回调按SUMO实际入场顺序使用设备。当同技术车辆入场顺序变化时，标签不再等于设备实际绑定车辆。原场景出现veh12/veh14、veh15/veh17交换。传播和干扰注入使用设备及MobilityModel对象，日志字符串不参与这些物理计算。

本轮分析依据 `nodes.csv` 中实际节点绑定重建每种技术的设备槽位→车辆映射，只在读取 `interference.csv` 时转换双端标签。原始日志保留；几何、PHY记录原本使用实际车辆身份，不作同样转换。转换后继续严格检查物理发送时间、消息标识、时长、候选唯一性和独立接收机总体，未降低审计要求。映射写入各配对结果的 `physical_dispatch_audit`。新增交换顺序及不完整绑定拒绝测试，分析测试共16项全部通过。

运行稳定性另行披露：18次运行中6次出现RT服务断言退出并自动恢复，合计9次。代理重放位置、重新求解待处理请求，不以解析传播替代。恢复会清空缓存，可能改变3 m阈值内的位置应用及RT采样序列，因此不能把这些运行称为无中断或逐比特可重放。详细次数、配置、种子及日志见最终结果和 `results/runtime-recovery.json`。
