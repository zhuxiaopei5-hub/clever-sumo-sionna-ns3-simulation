# VaN3Twin 模块关系



## 1. 模块总图

### 1.1 名称的包含关系

```text
VaN3Twin
├── ms-van3t            full-stack V2X simulator 它负责模拟车辆如何产生、发送和接收消息
│   ├── ns-3            network simulation engine 通用的网络仿真引擎，负责推进仿真时间、运行通信节点
│   ├── V2X stack       Application / Facilities / BTP + GeoNet / MAC + PHY 车辆通信的各层协议，把消息一层层往下传，直到发出去
│   └── mobility input  SUMO | CARLA + OpenCDA | GPS traces  告诉仿真器每辆车在哪里  IV-B 用的是 SUMO。
├── Sionna RT           ray-tracing channel  它根据建筑和车辆的 3D 模型，计算信号如何传播，并给出路径增益、时延和 LOS 标记。原版 ms-van3t 用统计公式估算这些量。
└── Coexistence module  TxTracker: inter-technology interference 它让 802.11p 和 NR-V2X 互相产生干扰。原版 ms-van3t 能让两种技术同时运行，但不计算它们之间的干扰。TxTracker 是这个模块在代码里的名字。
```
<img src="image-1.png" width=45%>

### 1.2 IV-B 主线（论文实验用的路线）

```text
 +------------------+   position updates    +------------------+
 |                  | --------------------> | sionna_proxy.py  |  our addition:
 |  ns-3 (ms-van3t) |   channel requests    |   (UDP 8103)     |  crash recovery
 |                  | --------------------> |        |         |
 |  CAM / CPM       |   path gain, delay,   |        v         |
 |  802.11p, NR-V2X | <-------------------- | sionna_server.py |
 |  TxTracker       |   LOS flag            |   (UDP 8104)     |
 |  MetricSupervisor|                       |    Sionna RT     |
 +------------------+                       +------------------+
      ^         |                                    ^
      | TraCI   |                                    | loaded at startup
    SUMO        |                           Sionna scene: buildings, ground,
                |                           car meshes, materials 
                |                                    ^
                |                                    | paper: OpenStreetMap + Blender
                |                                    | ours:  upstream SionnaCircleScenario
                v
   prr-*.csv, rx.csv --> analyze.py    --> PRR, DR
                     --> plot_sinr*.py --> SINR figures
```
<img src="image.png" width=50%>

**第 1 步：启动时，加载 3D 场景（图右下）**
Sionna 服务端读取场景，里面有建筑、地面、车辆模型和材质。
论文：场景用 OpenStreetMap + Blender 生成。
我们：直接用上游的 SionnaCircleScenario。
(*论文没有给出场景信息。* IV-B 只写了“20 辆车行驶在有建筑和障碍物的城市环境”，以及数字孪生按 Section III 的流程构建。正文没有说明具体地点、地图范围或车辆路线，所以无法重建完全相同的场景。
*上游已提供可运行的场景。* VaN3Twin 仓库的 README 和 Sionna 服务端都默认使用 SionnaCircleScenario，共存实验程序也有配套的 SUMO 路网和车辆路线。)

**第 2 步：车辆移动（图左下）**
SUMO 算出每辆车的位置，通过 TraCI 同步给 ns-3。

**第 3 步：把位置告诉 Sionna（中间第一个箭头）**
车辆移动超过 3 m 时，ns-3 发送 position updates，Sionna 把对应的车辆模型移到新位置。

**第 4 步：发消息前询问信道（中间第二个箭头）**
车辆发送 CAM 或 CPM 时，ns-3 发出 channel requests，相当于问：“这两辆车之间的信道现在怎么样？”

**第 5 步：Sionna 返回结果（中间向左的箭头）**
Sionna RT 做射线追踪后，返回三个量：
path gain	信号衰减了多少
delay	信号传播要多久
LOS flag	两车之间有没有直达路径

**第 6 步：ns-3 判断包能否收到（左框）**
802.11p、NR-V2X： 按各自的规则发送和接收。
TxTracker： 把另一种技术的发送算作干扰。
MetricSupervisor： 统计 PRR。

**第 7 步：输出和分析（图最下方）**
```
prr-*.csv, rx.csv --> analyze.py    --> PRR, DR
                  --> plot_sinr*.py --> SINR 图  
``` 

**右框为什么有两个程序**
sionna_proxy.py（端口 8103）： 我们加的中转站。ns-3 的请求先到这里，再转给服务端，结果也经它返回。服务端崩溃或卡死时，它会启动新的服务端并恢复车辆位置，ns-3 不会察觉。
sionna_server.py（端口 8104）： 真正处理请求的服务端，它调用 Sionna RT 做射线追踪。


## 2. 各模块的作用

### 2.1 车辆运动层

| 模块 | 作用 | 论文中 | 上周 | 本周 IV-B |
|---|---|---|---|---|
| **SUMO** | 交通仿真，产生每辆车的位置和速度 | IV-B 使用 | V2I 和紧急车辆示例 | 让 20 辆车按 `sumo_files_v2v_map` 的路网和路由行驶 |
| **TraCI** | ns-3 与 SUMO 之间的接口 | Figure 1 列出 | 读取车辆状态、控制车速和颜色 | 把车辆位置同步到 ns-3 节点 |
| **CARLA** | 3D 世界、车辆物理和传感器 | 仅列为可选接口，实验未用 | Town06 三维联动 | **不使用** |
| **OpenCDA** | 协同驾驶场景、车辆控制和感知逻辑 | 仅列为 CARLA 的接口 | 启动 `ms_van3t_example` | **不使用** |
| **OpenCDAClient** | ns-3 这一侧连接 OpenCDA 的客户端 | 对应 Figure 1 的 OpenCDA CI | 通过 1337 端口获取车辆信息 | **不使用** |

### 2.2 通信仿真层

| 模块 | 作用 | 论文中 | 上周 | 本周 IV-B |
|---|---|---|---|---|
| **ns-3** | 离散事件网络仿真引擎 | ms-van3t 的底层 | 运行所有示例 | 推进仿真时间，运行全部通信节点 |
| **ms-van3t** | 在 ns-3 上提供完整的 V2X 协议栈和移动性接口 | VaN3Twin 的基础，也是对比基线 | 使用其 SUMO、CARLA 示例 | 实验程序 `v2v-coexistence-80211p-nrv2x` 属于这一层 |
| **VDP** | 向协议栈提供车辆位置、速度等信息 | Figure 1 列出 | 随示例运行 | 为 CAM 等消息提供车辆状态 |
| **CAM / CPM** | ETSI 标准消息：CAM 广播车辆自身状态，CPM 广播感知到的目标 | IV-B 的业务流量 | CARLA 示例中统计收发数 | 每辆车按 ETSI 规则周期发送，是被统计的数据包 |
| **DENM** | ETSI 事件预警消息 | IV-B 未提及 | V2I 速度建议中使用 | **不使用** |
| **802.11p（DSRC）** | 一种车联网无线技术 | IV-B 的 10 辆车 | SUMO 和 CARLA 示例 | 偶数编号的 10 辆车，3 Mbps，10 MHz |
| **NR-V2X（C-V2X）** | 另一种车联网无线技术 | IV-B 的 10 辆车 | SUMO 和 CARLA 示例 | 奇数编号的 10 辆车，MCS 14 |
| **LTE-V2X** | 较早的蜂窝车联网技术 | 框架支持，IV-B 未用 | 紧急车辆示例 | **不使用** |
| **TxTracker（共存模块）** | 让一种技术的发送成为另一种技术的干扰 | IV-A 提出，是论文的主要贡献之一（论文称 coexistence module，TxTracker 是代码中的名字） | 未使用 | `--interference=true` 时开启（A2、B、C 组） |
| **MetricSupervisor** | 统计 PRR、时延等指标 | 未单独介绍 | 产生部分 PRR 和时延日志 | 按 150 m 范围计算 PRR |

### 2.3 无线信道层

| 模块 | 作用 | 论文中 | 上周 | 本周 IV-B |
|---|---|---|---|---|
| **Sionna RT** | 根据 3D 场景做射线追踪，计算路径增益、时延和 LOS | VaN3Twin 的核心 | 未使用 | 版本 1.0.1，只用 CPU，最多 3 次交互（另有 5 次交互的单种子对照） |
| **Sionna 服务端** | 独立进程，接收位置更新和信道请求 | 通过 UDP 与 ms-van3t 通信 | 未使用 | `work/ivb/sionna_server.py`，在上游服务端上加入了 LOS 和天线高度修正 |
| **3GPP / CNI 统计模型** | 用概率模型和公式估算信道 | vanilla ms-van3t 的方法 | 示例默认使用 | A、A2、A3、B 组的接收功率来自这里 |
| **`SionnaCircleScenario`** | Sionna 使用的 3D 场景 | 论文未公开 IV-B 场景；车辆数相符，但建筑材料与 Table I 不一致，因此无法确认 | 未使用 | 上游示例场景：建筑、地面和 101 个 `car_N` 车辆网格 |
| **OpenStreetMap、Blender、Blosm** | 从真实地图生成 3D 场景 | 论文用来构建 Section III 和 IV-B 的数字孪生 | 未使用 | **IV-B 未使用** |


### 2.4 运行环境

| 模块 | 作用 |
|---|---|
| **Podman 容器** | 隔离运行环境。`van3twin-carla` 用于 CARLA 路线，`van3twin-ivb`、`-b`、`-c` 是 IV-B 的三条并行通道 |
| **`sionna101` 虚拟环境** | Sionna RT 1.0.1 的 Python 环境 |
| **`msvan3t_carla` conda 环境** | OpenCDA 的 Python 3.7 环境 |
| **Dr.Jit、Mitsuba** | Sionna RT 的底层计算和渲染库。随机崩溃就出现在 Dr.Jit |

## 3. IV-B 中一个数据包的流程

1. **车辆移动：** SUMO 更新位置，经 TraCI 同步给 ns-3。
2. **更新场景：** 车辆移动超过 3 m 时，ns-3 把位置发给 Sionna，Sionna 移动对应的车辆网格。
3. **产生消息：** 某辆车按 ETSI 规则生成 CAM 或 CPM，经协议栈交给 802.11p 或 NR-V2X 的物理层。
4. **查询信道：** 物理层向 Sionna 请求路径增益、时延和 LOS 标记。
5. **登记干扰：** TxTracker 记录这次发送，让使用另一种技术的接收车辆把它算作干扰。
6. **判断接收：** 接收端根据信号功率、噪声和干扰算出 SINR，决定能否解码。
7. **记录结果：** MetricSupervisor 统计 PRR，`--rx-log` 写入 `rx.csv`。
8. **事后分析：** `analyze.py` 和 `plot_sinr*.py` 生成 PRR、DR 和 SINR 图。

第 2、4 步在不用 Sionna 的组别里不会发生；第 5 步只在共存模块打开时发生。
CAM 和 CPM 都是广播，一条消息可能被多辆车收到，也可能只有部分车收到。这些接收结果就是 PRR 和 SINR 的统计来源。

## 4. 五组实验实际打开了哪些模块

所有组别都使用 SUMO、ns-3 和相同的实验程序，差别只在下面三项：

| 组别 | TxTracker（共存） | LOS 来源 | 接收功率来源 | 对应论文 | 802.11p PRR | NR-V2X PRR | 论文 NR-V2X |
|---|---|---|---|---|---|---|---|
| A | 关 | 随机 | 3GPP / CNI | 无（我们的对照） | 0.941 | 0.974 | 无 |
| A2 | 开 | 随机 | 3GPP / CNI | 无（我们的对照） | 0.725 | 0.957 | 无 |
| **A3** | 关 | Sionna | 3GPP / CNI | vanilla ms-van3t | 0.724 | 0.972 | 97% |
| **B** | 开 | Sionna | 3GPP / CNI | ms-van3t + 共存模块 | 0.613 | 0.958 | 93% |
| **C** | 开 | Sionna | Sionna | 完整 VaN3Twin | 0.720 | 0.865 | 84% |

**对比时每次只看一个变化：**

| 对比 | 变化的模块 | 回答的问题 |
|---|---|---|
| A3 → B | TxTracker | 共存干扰有多大影响？ |
| B → C | 功率和时延的来源（3GPP → Sionna） | 换成射线追踪后结果有什么不同？ |
| A → A3 | LOS 的来源（随机 → Sionna） | 为什么最初的 A 组和论文不一样？ |


## 5. 后续用哪些模块

| 目标 | 需要的模块 | 不需要 |
|---|---|---|
| 复现或继续分析 IV-B | SUMO、ns-3（ms-van3t）、TxTracker、Sionna RT | CARLA、OpenCDA |
| 在自己的场景上测车辆间通信 | 以上模块，加 `custom-scene` 工具链和 3D 建模工具（Blender 最方便，但不是必须） | CARLA、OpenCDA |
| 测通信对感知或控制的影响 | 以上模块，加 CARLA 和 OpenCDA，并补上 LOS 修复和共存模块 | 无 |
| 仿真 ClEVER 的 160 MHz WiFi | 现有的 802.11p / NR-V2X 协议栈不能直接支持，需要另行设计方案 | 无 |

## 6.后续工作讨论
1. **建立场景，道路，车辆（移动的），路边单元V2X、路边单元WiFi（静止的）**
2. **Sionna可以接收V2X节点，得到信号衰减结果；WiFi的衰减结果可以用？**
3. **ns-3有V2X模块，WiFi模块如何套到路边单元与车辆节点上？**

**讨论：
WiFi的仿真衰减模型应该有很多，先确定能在这里用的，其次确定是否跟我们的实际相匹配？
WiFi是否会影响？共存的影响？**