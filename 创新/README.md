# SUMO + Sionna RT + ns-3 车辆双无线联合仿真

一辆车以 5 m/s 沿 120 m 直路行驶，经过间隔 15 m 的五个 WiFi 路边节点。车载 OBU 通过 NR-V2X PC5 接收信标、反馈接收状态，RSU 经有线 UDP 调度 WiFi 节点发送和补传同一文件。WiFi 数据面采用 802.11ax HE 广播，80 MHz、NSS1、MCS7，中心频率 5.29 GHz。PC5 采用 5.89 GHz、10 MHz 的侧链配置。

本仓库包含场景构建、SUMO 配置和轨迹、Sionna 射线计算、ns-3 业务及信道回放、模型参数、批量对照、统计绘图、历史结果和业务动图。第三方 ns-3 / NR-V2X / automotive 源码位于 `third_party/ns-3-dev/`，保留原许可及文件哈希。

- [完整运行指南](./docs/运行指南.md) 给出从环境准备、场景重建、信道计算到接包统计的命令。
- [源码作用与业务路径](./docs/源码说明.md) 标明各模块入口和通信方式。
- [本次打包与复跑核查](./verification/verification-20261213.json) 记录实际验证结果。
- [原实验报告与图表](./reports/straight-road-monitor/直路车辆通信联合仿真实验报告.md) 说明原直路实验、指标口径和各图作用。
- [业务过程 GIF](./reports/straight-road-monitor/outputs/车辆通信业务过程_实验回放版_20261210.gif) 展示补传诊断和长文件移动传输。

![SUMO 路网与轨迹](./workspace/straight-road-scene/figures/sumo-layout.png)

![Sionna 场景](./workspace/straight-road-scene/figures/sionna-scene.png)

## 从已有信道开始运行

配置好匹配的 VaN3Twin / ns-3 SDK 后，在仓库的 `创新/` 目录执行以下命令。环境配置和从源码构建 SDK 的方法见运行指南。

```bash
python3 workspace/straight-road-monitor-v2/build.py
python3 workspace/straight-road-monitor-v2/run.py \
  --input workspace/straight-road-reception/inputs/straight-24s \
  --output verification/local-manual/double --window 2
```

输出目录中 `packets.csv` 记录业务事件，`wifi-phy.csv` 记录 WiFi 物理层收发，`pc5-phy.csv` 记录侧链事件，`channel-applied.csv` 记录实际使用的 Sionna 信道样本，`mobility-replayed.csv` 记录节点位置，`run-summary.json` 汇总计数。

## 联合仿真数据流

```text
SUMO 路网 / 路线
        ↓ FCD XML
Python 放置车辆、车体和天线端点
        ↓ Sionna RT API
mobility.csv + channels.csv
        ↓ 按时间戳回放
ns-3 WiFi + NR-PC5 + 有线链路 + 业务状态机
        ↓
逐帧日志 → 统计图、报告、动图
```

SUMO 生成移动轨迹。Sionna 每 0.1 秒计算各频段的有向信道。ns-3 在实际发射时刻查询对应记录，结合队列、竞争、接收功率和误码模型计算车辆接包。车辆的 PC5 反馈驱动 RSU 授权、源帧补传和发送节点切换。

## 已保存的基线结果

| 实验 | 原记录结果 |
|---|---|
| 双块授权短文件 | 2,560 个源帧交付完成，2,557 帧直接接收，3 帧由模型 FEC 恢复 |
| 双块授权耗时 | 从首源帧交给 MAC 到完成交付约 0.839245 秒 |
| 关闭 FEC 的缺帧诊断 | 主动丢弃序号 7，PC5 反馈和有线指令触发选择性补传后完成交付 |
| 长文件动态选点第 1 轮 | 最终收齐 / 恢复 58,130 / 65,536 个源帧，22 次切换 |
| 五轮长文件配对 | 动态选点平均交付 88.7100%，固定 WiFi 1 平均交付 75.7462% |

原实验报告、五轮重复结果和本次检查均记录各自的运行编号。历史逐包文件以 `evidence/` 下带 SHA-256 的压缩包保存，可用 `python3 tools/restore_evidence.py` 恢复。源码与路径移植清单见 `environment/export-manifest.json`。

当前场景使用离线轨迹和信道回放、固定 MCS、理想擦除恢复及基于日志的注入节奏。信道按 0.1 秒快照保持，连续多普勒、AX210 固件和真实主机指令执行属于后续模型扩展范围。
