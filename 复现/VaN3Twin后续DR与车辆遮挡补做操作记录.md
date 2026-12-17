# VaN3Twin 后续 DR 与车辆遮挡补做操作记录

> 仓库版请先查看[复现入口](./README.md)。文中宿主机路径沿用原实验记录，在新机器上请将项目根目录改为克隆后的 `复现/` 目录。

日期：2026-11-14。本文记录在本机实际实施的修改、验证方法与补跑命令。

<!-- RESULTS_START -->
**已完成：** 原20车场景、六车空旷遮挡场景、六车路侧反射场景均补跑 B/C 各3个种子，共18次正式运行；另保留弱信号与无有效路径诊断记录。
编译与最终短测试通过；A2 观测开关对照的成功接收日志及两份 PRR 文件逐字节一致。

|原场景新增指标|三种子 DR_all 均值|三种子 DR_union 均值|
|---|---:|---:|
|interferer_detection / DSRC-to-NR|13.19%|16.11%|
|sinr_decodability / PSSCH|7.81%|8.25%|

**覆盖限制：** 原场景 DSRC→NR 的严格时刻匹配率仅为 1.88%～2.03%（按种子与B/C分别计算）；该方向的DR只描述这些匹配候选，不能推广到全部发送事件。

完整数据、匹配率、跳过原因和遮挡区段见 [补充实验结果](VaN3Twin补充DR与车辆遮挡实验结果.md)。
<!-- RESULTS_END -->

**解释结果前需注意：现有共存代码会重复注入同一跨技术干扰信号，影响SINR。** 本轮保留既有物理行为，去重仅用于候选事件统计。证据、影响和后续修正方向见 [干扰重复注入核查](work/ivb/dr/干扰重复注入核查.md)。

## 1. 本次补做的内容

1. 在共存模块中记录每一个候选干扰信号，保留“计入”和“忽略”两种判断。
2. 在 NR 接收缓冲完成 SINR 计算后、SCI 筛选前记录 PSCCH/PSSCH 候选信号。
3. 接入 `RxPscchTraceUe`、`RxPsschTraceUe`，保存成功、损坏、SINR、TBLER、MCS、资源块及重传信息。
4. 单独记录 PSSCH 没有预期传输块、HARQ 已解码重传等跳过原因。
5. 对齐 B/C 的发送事件，报告未匹配事件、重复登记次数和报文指纹匹配情况。
6. 在 Sionna 当前缓存的实际网格上检查直达线段，区分静态遮挡和车辆遮挡。
7. 新增六车场景，让 3 m 高的车辆反复穿过通信链路，验证 NLOSv 检测和分组分析。

原有 `work/ivb/run_one.sh`、历史实验结果和早期源码导出包保留。本次工具及新日志放在单独目录中。

## 2. 目录与文件

项目目录：

```text
/home/zxp/Documents/Codex/2026-10-25/https-github-com-drivex-devs-van3twin
```

| 路径（相对项目目录） | 用途 |
|---|---|
| `work/ivb/dr/patch_diagnostics.py` | 校验源码、保存备份、应用或恢复补丁 |
| `work/ivb/dr/ivb-diagnostics.h` | 日志输出、空中发送标记、逐车天线高度 |
| `work/ivb/dr/diagnostics.patch` | 相对本机原文件的 C++ 修改差异 |
| `work/ivb/dr/backup/` | 修改前的原文件；恢复时使用 |
| `work/ivb/dr/patch-manifest.json` | 修改前后文件 SHA-256 |
| `work/ivb/dr/run_diagnostics.py` | 在容器内执行一组实验，保存参数与退出状态 |
| `work/ivb/dr/run_batch.py` | 在一个容器中顺序执行多个种子 |
| `work/ivb/dr/sionna_server.py`、`geometry.py` | 复用原服务端并增加几何诊断 |
| `work/ivb/dr/analyze_diagnostics.py` | 对齐 B/C、计算 DR、输出覆盖情况 |
| `work/ivb/dr/make_blockage_scene.py` | 创建专用车辆遮挡场景 |
| `work/ivb/dr/blockage-scene/` | 独立的 SUMO 路网、车辆模型和 Sionna 场景 |
| `work/ivb/dr/blockage-wall-scene/` | 增加路侧反射墙的第二份控制场景 |
| `work/ivb/dr/patched-source/` | 已从实际容器导出的六个修改后源文件 |
| `work/ivb/dr/runs/` | 新实验的原始日志 |
| `work/ivb/dr/results/` | 统计表、JSON 和结果 Markdown |

容器内 `/workspace` 对应项目目录下的 `work`。真正编译运行的源码仍位于容器内：

```text
/home/sim/VaN3Twin/ns-3-dev
```

组件之间的分工：SUMO 计算交通运动，ns-3 计算无线通信，Sionna 计算传播路径。ns-3 通过 TraCI 的 TCP 连接推进 SUMO，并查询车辆位置、速度和朝向。TraCI 的“二进制协议”是双方传输这些命令和数据的字节格式，编码、解析由接口库完成，详见 [SUMO 官方协议说明](https://sumo.dlr.de/docs/TraCI/Protocol.html)。

## 3. 修改了哪些源码

| 文件（相对容器内 ns-3 根目录） | 修改内容 |
|---|---|
| `src/automotive/model/TxTracker/txTracker.cc` | 两个方向的候选干扰功率、实际门限及是否计入干扰 |
| `src/automotive/model/TxTracker/ivb-diagnostics.h` | 新增公共诊断头文件 |
| `src/nr/model/nr-spectrum-phy.cc` | 给发送副本附加标记；记录 SCI 筛选前 SINR 和提前跳过原因 |
| `src/automotive/examples/v2v-coexistence-80211p-nrv2x.cc` | 接入两类解码跟踪，保存车辆与节点对应关系 |
| `src/sionna/model/sionna-connection-handler.cc` | 诊断开启时向信道请求附加仿真时间，供几何事件对齐 |
| `src/traci/model/traci-client.cc` | 专用场景可逐车配置天线高度；未配置时沿用原值 |

`IVB_DIAG_DIR` 控制诊断输出。空中标记只添加到发送副本的 PacketTag，不修改报文字节，也不额外调用随机数。原共存模块的重复干扰登记行为未在本任务中改变，统计时明确报告并合并相同的候选事件。

## 4. 本机重新应用补丁和编译

在宿主机终端执行：

```bash
cd /home/zxp/Documents/Codex/2026-10-25/https-github-com-drivex-devs-van3twin
podman start van3twin-ivb
podman exec van3twin-ivb python3 /workspace/ivb/dr/patch_diagnostics.py /home/sim/VaN3Twin/ns-3-dev
podman exec van3twin-ivb bash -lc 'cmake --build cmake-cache --target v2v-coexistence-80211p-nrv2x -j 3'
```

补丁脚本会先校验全部目标文件，再写入源码；相同补丁可以重复执行。遇到未识别的额外源码修改会拒绝覆盖，不能通过删除备份绕过检查。

如果使用 `van3twin-ivb-b`、`van3twin-ivb-c`，也需要分别应用补丁并编译。三个容器挂载同一个 `work` 目录，源码和编译产物各自独立。

## 5. 短测试和观测影响检查

每次使用新的结果目录；脚本拒绝覆盖已有非空目录。

```bash
podman exec van3twin-ivb python3 /workspace/ivb/dr/run_diagnostics.py B /workspace/ivb/dr/runs/check-new/B-seed1 --sim-time 6 --limit 1200
podman exec van3twin-ivb python3 /workspace/ivb/dr/run_diagnostics.py C /workspace/ivb/dr/runs/check-new/C-seed1 --sim-time 6 --limit 1200
python3 work/ivb/dr/analyze_diagnostics.py work/ivb/dr/runs/check-new/B-seed1 work/ivb/dr/runs/check-new/C-seed1 --output work/ivb/dr/results/check-new
```

6 秒测试只检查日志链路、事件标识和失败记录，不能作为完整 PRR 或论文实验结论。

用 A2 分别开启和关闭诊断，比较接收日志及 PRR 文件：

```bash
podman exec van3twin-ivb python3 /workspace/ivb/dr/run_diagnostics.py A2 /workspace/ivb/dr/runs/check-impact/on --sim-time 6
podman exec van3twin-ivb python3 /workspace/ivb/dr/run_diagnostics.py A2 /workspace/ivb/dr/runs/check-impact/off --sim-time 6 --no-diagnostics
cmp work/ivb/dr/runs/check-impact/on/rx.csv work/ivb/dr/runs/check-impact/off/rx.csv
cmp work/ivb/dr/runs/check-impact/on/prr_11p.csv work/ivb/dr/runs/check-impact/off/prr_11p.csv
cmp work/ivb/dr/runs/check-impact/on/prr_nrv2x.csv work/ivb/dr/runs/check-impact/off/prr_nrv2x.csv
```

`cmp` 没有输出且退出码为 0 表示内容一致。这只能证明本次对照条件下未观察到影响，不能保证所有场景完全无影响。

## 6. 补跑原来的 B/C 实验

保持原场景的 20 车、50 秒、最大 3 次交互，运行种子 1、2、3。运行器启用先前验证过的 LOS、1.8 m 天线高度和关闭未使用速度设置的修正。

本次显式使用已有的 SUMO 1.18 环境；旧 IV-B 容器默认命令指向 1.12，因此本次新结果必须单独报告，不能无条件拼入旧实验均值。具体版本保存在每次运行的 `metadata.json`。

两个宿主机终端分别执行：

```bash
podman start van3twin-ivb van3twin-ivb-c
podman exec van3twin-ivb python3 /workspace/ivb/dr/run_batch.py B /workspace/ivb/dr/runs/main-final-50s --sim-time 50 --seeds 1,2,3
```

```bash
podman exec van3twin-ivb-c python3 /workspace/ivb/dr/run_batch.py C /workspace/ivb/dr/runs/main-final-50s --sim-time 50 --seeds 1,2,3
```

同一容器不能同时跑两个实验：服务端端口、SUMO 端口和场景状态不能共用。运行器用文件锁避免这种冲突；清理时只停止自己启动的进程组。

每组完成后保存 `DONE`。异常时保存 `FAILED`，该目录不参加正式统计。恢复批处理会跳过已有 `DONE`；对未完成的非空目录，应保留日志并改用新的输出分组。

对于另一容器正在执行的同配置任务，运行器通过心跳等待并复用结果；不会重复写入同一实验目录。陈旧目录或参数不一致时仍拒绝覆盖。本轮始终保持最多三路射线追踪。

## 7. 车辆遮挡场景

专用场景有 6 辆车。5 辆普通车停在同一段道路上，另一辆 3 m 高的车辆在独立环路上反复穿过它们之间。场景仅有地面，没有建筑，方便核对车辆遮挡。

普通车车身高 1.5 m，天线高 1.8 m，网格中心高 0.75 m；高车身车辆高 3 m，天线高 3.3 m，网格中心高 1.5 m。尺寸和高度相互对应；平面位置与朝向沿用上游SUMO映射。场景使用 0.25 m 的位置更新阈值，减少短时遮挡被缓存跳过的机会。

已有场景无需重建。若想创建第二份场景，使用新的目录：

```bash
podman exec van3twin-ivb /home/sim/venvs/sionna101/bin/python /workspace/ivb/dr/make_blockage_scene.py /workspace/ivb/dr/blockage-scene-new
```

补跑专用场景：

```bash
podman exec van3twin-ivb python3 /workspace/ivb/dr/run_batch.py B /workspace/ivb/dr/runs/blockage-final --project /workspace/ivb/dr/blockage-scene --sim-time 30 --seeds 1,2,3
podman exec van3twin-ivb python3 /workspace/ivb/dr/run_batch.py C /workspace/ivb/dr/runs/blockage-final --project /workspace/ivb/dr/blockage-scene --sim-time 30 --seeds 1,2,3
```

几何分类使用实际三角网格，不以 `los=0` 代替车辆遮挡。若线段碰到静态网格，分类为 `NLOS-static`；仅被其他车辆挡住时为 `NLOSv`；无遮挡为 `LOS`。日志保留遮挡车辆 ID。收发车辆自己的网格不算第三方遮挡物。

### 7.1 有效反射路径的第二份控制场景

空旷场景暴露出上游的一个重要统计边界：没有求得有效路径时，服务端返回 **300 dB 占位损耗**，超过原程序的120 dB传播过滤上限，因此 PHY 日志中可能根本没有这些遮挡事件。此时 `NLOSv` 匹配子集为空，应报告 `N/A`，不能报告为零差异。

第二份场景在 `y=45 m` 放置长240 m、高8 m的路侧混凝土反射墙；高车身车辆的环路最高约34 m，墙位于环路之外，避免穿墙。收发车辆之间的直达线位于道路上，墙不构成这条直达线的静态遮挡。其他车辆、路网、天线高度和运行参数与空旷场景一致。该场景用于观察车辆挡住直达线时，仍存在墙面反射路径的情况。

创建新副本和运行：

```bash
podman exec van3twin-ivb /home/sim/venvs/sionna101/bin/python /workspace/ivb/dr/make_blockage_scene.py /workspace/ivb/dr/blockage-wall-scene-new --reflection-wall
podman exec van3twin-ivb-b python3 /workspace/ivb/dr/run_wall_matrix.py
```

`run_wall_matrix.py` 使用已创建的 `blockage-wall-scene`，B/C各运行3个种子、30秒，保留原120 dB过滤上限，并启用有效路径审计。结果在 `runs/blockage-wall/`。

### 7.2 无有效路径的辅助诊断

另外准备了独立的观测程序，将 NR 传播过滤上限提高到350 dB，以便在诊断中覆盖300 dB占位值。它不覆盖原程序和共享库，只用于解释缺失事件，不能与原120 dB配置混算性能均值：放宽过滤也可能改变同技术干扰和实际接收行为。

```bash
podman exec van3twin-ivb-b python3 /workspace/ivb/dr/build_wide_capture.py --max-loss-db 350
podman exec van3twin-ivb-b python3 /workspace/ivb/dr/run_diagnostics.py C /workspace/ivb/dr/runs/wide-check-new/C-seed1 --project /workspace/ivb/dr/blockage-scene --sim-time 30 --binary /workspace/ivb/dr/ns3-ivb-wide-capture-350
```

该版本自动生成 `pathloss_audit.csv`，记录时间、链路、路径损耗、有效路径数量和无有效路径标记。有效路径数为零只反映当前采样与求解结果，**不能证明真实环境中不存在传播路径**。对应极低SINR也不是实测值。

## 8. 每次运行会生成什么

| 文件 | 内容 |
|---|---|
| `metadata.json` | 命令、种子、时长、版本、场景与二进制校验值、环境修正和退出状态 |
| `interference.csv` | 两个方向的干扰候选，包含被忽略的信号 |
| `phy_candidates.csv` | NR 接收缓冲中 SCI 筛选前的 PSCCH/PSSCH SINR |
| `phy_decisions.csv` | 实际解码跟踪，包含损坏状态、TBLER、MCS、资源块和重传字段 |
| `phy_skips.csv` | 未建立预期 TB、HARQ 已解码重传等跳过原因；无此类事件时文件可不存在 |
| `nodes.csv` | 车辆进入时间、节点 ID 与通信技术 |
| `sionna_geometry.csv` | 信道查询的仿真时间、网格版本、遮挡分类和遮挡物 |
| `geometry_snapshots.jsonl` | 射线重算后实际使用的车辆位置快照 |
| `pathloss_audit.csv` | 在启用审计的控制场景中记录路径损耗、有效路径数和占位情况 |
| `rx.csv` | 兼容原分析程序的成功接收日志 |
| `ns3.log`、`proxy.log`、`server-*.log` | 仿真及自动恢复服务日志 |

`nodes.csv` 在节点进入时记录的 RNTI 可能尚为 0；统计程序从实际接收跟踪建立 RNTI 与节点的映射，不把初始值当成最终标识。

## 9. 怎么计算和解释 DR

### 9.1 干扰者检测

事件键为发送时刻、方向、发送车、接收车、信号时长和频谱占用。对完全重复且判断一致的登记合并为一个物理候选事件，并另报重复行数；重复键判断冲突时直接报错。

- NR → 802.11p：记录加接收增益后的干扰功率与该接收机实际灵敏度。
- 802.11p → NR：记录路径损耗与原模块的 120 dB 路径损耗门限。

不能把两个方向统一套成一个接收功率门限。

### 9.2 SINR 可解码性

使用论文表 III 的 10 dB 判据：`SINR_linear >= 10`。对齐同一发送时刻、发送车、接收车、PSCCH/PSSCH 信道和资源块，分别统计两个信道。

SINR 比较的总体是无线发送事件；相同事件的完整报文指纹是否一致另行报告。完整指纹相同的 SINR 子集也单独列出。对实际解码结果的比较只使用指纹相同且两边都有明确结果的事件，避免把不同内容的报文混为同一包。

### 9.3 实际解码和跳过事件

实际解码与 SINR 判据分别统计。`no_expected_tb` 表示此次未进入数据解码链；`harq_already_decoded` 表示之前已成功解码而跳过本次重传，单独报告，不记为新的解码失败。未被日志解释的事件记为 `no_outcome_record`，不能默认为成功或失败。

### 9.4 两种分母都保留

对严格匹配的事件保存四格表：两组都为正、仅 B 为正、仅 C 为正、两组都为负。

```text
不一致数 = 仅 B 为正 + 仅 C 为正
DR_all = 不一致数 / 全部匹配事件数
DR_union = 不一致数 / 至少有一组为正的匹配事件数
```

空集合输出 `N/A`，不输出 0%。同时报告 B/C 各自的匹配率、未匹配数。未匹配信号不是已经证实的判断不一致。

覆盖率按干扰方向和 PHY 信道分别列出，避免事件较多的一类掩盖另一类的低匹配率。严格时刻匹配下，低覆盖子集的 DR 只能解释该子集。

DR表示两套判断的分歧，不能单凭DR大小判断模型准确率；正确性仍需要实测或其他可靠参考。

频繁遮挡链路采用本次明确给出的规则：C组至少观测到两段NLOSv，且该有向链路至少10%的查询为NLOSv。这里是查询占比，不是时间占比。程序另存遮挡观测区段及相邻查询时间，避免假定精确的物理切换时刻。启用路径审计时，`valid_paths` 与 `NLOSv_valid_paths` 另行排除没有有效路径的查询。

## 10. 生成统计结果

例如统计原场景种子 1：

```bash
python3 work/ivb/dr/analyze_diagnostics.py work/ivb/dr/runs/main-final-50s/B-seed1 work/ivb/dr/runs/main-final-50s/C-seed1 --output work/ivb/dr/results/main-seed1
```

统计遮挡场景种子 1：

```bash
python3 work/ivb/dr/analyze_diagnostics.py work/ivb/dr/runs/blockage-final/B-seed1 work/ivb/dr/runs/blockage-final/C-seed1 --output work/ivb/dr/results/blockage-seed1
```

种子 2、3 按同样方式处理。程序校验种子、时长、交互次数、场景、二进制、SUMO 版本和 C++ 补丁记录一致，避免混用设置不同的实验。

在宿主机汇总全部正式结果：

```bash
python3 work/ivb/dr/finalize_results.py
```

此命令仅在三组场景的三个种子全部完成后更新总结果和本文开头的完成状态；使用 `--watch` 可等待已启动实验完成后自动汇总。它不启动新的仿真。

查看18次正式运行的完成状态和当前仿真时间：

```bash
python3 work/ivb/dr/status.py
```

每个统计目录生成 `summary.json`、`metrics.csv`、`结果.md`。原有 `analyze.py` 仍可读取新实验的 `rx.csv`，用于成功接收层 PRR、SINR 和逐包接收 DR；这些指标与本次新增的传播层 DR 分开解释。

## 11. 如何恢复源码

仅在该容器没有实验运行时执行：

```bash
podman exec van3twin-ivb python3 /workspace/ivb/dr/patch_diagnostics.py /home/sim/VaN3Twin/ns-3-dev --restore
podman exec van3twin-ivb bash -lc 'cmake --build cmake-cache --target v2v-coexistence-80211p-nrv2x -j 3'
```

其他两个容器需要分别恢复。恢复脚本不会删除历史结果。若补丁之后又有人修改了目标源码，校验会阻止直接覆盖。

## 12. 结果边界和依据

- 新增的 PHY 可解码性统计针对 NR-V2X，区分 PSCCH 和 PSSCH；没有声称已经补全 802.11p 的失败接收 SINR 链路。
- 现有共存模块的重复干扰注入已定位但未在本轮改变，因此这些SINR结果反映既有实现，不能当作该实现完全正确的验证。
- 空旷场景中的无有效路径占位值、路侧反射场景中的有效射线路径、独立350 dB观测版本必须分开解释。
- 接收候选来自进入 NR 接收缓冲的信号。传播过滤或半双工阶段未进入缓冲的信号不自动当作解码失败。
- NLOSv 事件子集与论文“频繁 NLOSv 车辆集合”的筛选口径并不自动相同；新建六车场景是机制验证，不能代替论文原场景。
- B/C 的模型差异可能改变无线接入时刻和报文内容，因此必须结合匹配率判断 DR 的代表性。
- 运行正常完成后仍可能看到 SUMO 的 `peer shutdown` 清理提示。本次以 ns-3 返回值、完整仿真结束标记、诊断覆盖和服务端错误记录分别核验，不把这条提示隐去。
- 这次补做不包含实测数据验证和论文 IV-C 可扩展性实验。

论文依据：[VaN3Twin 论文 v2](https://arxiv.org/html/2505.14184v2)，重点为式 (9)、表 III、表 IV 和第 IV-B 节。论文图 9 给出一般场景和频繁车辆遮挡条件下的两类传播层 DR；本文保留具体分母、事件总体和筛选方法，避免仅以数值接近作为复现依据。

<!-- FOLLOWUP_FIXED_V2 -->
后续已开始修复物理层重复干扰注入，并以5次交互和稳定消息标识开展独立重跑。本文保留旧18次运行的结果；新修改和新结果见 [IV-B修正与5次交互复现记录](VaN3Twin第IV-B节修正与5次交互复现记录.md)。
