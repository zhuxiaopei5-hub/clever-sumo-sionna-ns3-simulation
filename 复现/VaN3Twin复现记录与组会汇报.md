# VaN3Twin 数字孪生复现记录与组会汇报

> 仓库版请先查看[复现入口](./README.md)。文中宿主机路径沿用原实验记录，在新机器上请将项目根目录改为克隆后的 `复现/` 目录。

更新时间：2026-10-29  
项目：[DriveX-devs/VaN3Twin](https://github.com/DriveX-devs/VaN3Twin)  
用途：保存已完成的复现过程，指导日后重新启动，并作为组会汇报提纲。

> 操作约定：`zxp@...$` 表示宿主机终端；`sim@...$` 表示 Podman 容器终端。只复制代码块中的命令，不复制提示符和示例输出。下文的环境路径适用于本机现有容器，不保证在其他机器上直接可用。

## 一、目前完成到什么程度

1. 已运行 SUMO + ns-3 的 V2I 车路协同示例，看到路网、车辆运动和车辆颜色变化，并记录通信指标及车辆速度。
2. 已运行 SUMO + ns-3 的紧急车辆提醒场景，观察到普通车辆变色和让行；分别运行了 802.11p、LTE-V2X 和 NR-V2X 示例。
3. 已运行 CARLA 0.9.12 + OpenCDA + ns-3 的三维场景：使用同一个 `ms_van3t_example` 场景配置，分别完成 802.11p 和 NR-V2X 的一次联动；NR-V2X 运行时观察到车辆运动，两次 ns-3 均返回 `NS3_EXIT=0`，日志中有 CAM 和 CPM 的发送及接收记录。
4. 已保存容器镜像 `localhost/van3twin-ready:carla-opencda-80211p-nrv2x-verified`。后续为 NR 示例新增了 CAM CSV 记录选项并编译成功；该修改发生在上述镜像提交之后，现有容器中有此修改，旧镜像不一定有。

这里的“复现”指已经在本机运行项目提供的相应场景，并观察到预期的联动现象；不等于已复现论文中的全部实验条件和数值，也不等于已完成通信性能的严格对比。

## 二、复现逻辑：各组件做什么

```text
CARLA：三维道路、车辆、传感器与场景
          ↕
OpenCDA：协同驾驶场景、车辆控制及感知逻辑
          ↕  控制接口 / 数据交换
ns-3 / VaN3Twin：无线网络、车联网消息与通信仿真
```

在三维实验中，CARLA 负责提供道路和车辆的三维环境；OpenCDA 创建并管理协同驾驶场景；ns-3 根据接入的车辆状态模拟 802.11p 或 NR-V2X 通信。CAM 可用于传播车辆自身状态，CPM 可用于传播协同感知信息。车辆是否移动、日志里是否有发送与接收，是判断联动运行的基本证据。

SUMO 实验采用另一条路径：SUMO 负责交通与车辆运动，ns-3 负责通信，二者通过 TraCI 联动；车辆接收道路侧的建议后，其速度可能受到控制。SUMO 二维结果和 CARLA 三维结果属于不同场景，不能把数值直接混在一起比较。

### 为什么先做 SUMO，再做 CARLA

- SUMO 场景资源消耗较小，适合先验证 ns-3 构建、通信消息与车辆控制闭环。
- 在此基础上引入 CARLA 与 OpenCDA，增加三维环境、感知和协同驾驶，问题更容易分层定位。
- 先固定一个场景跑通 802.11p，再切换到 NR-V2X，验证两套通信示例分别能够接入三维场景。
- “分别能运行”是功能验证；若要声称某种技术性能更好，还必须控制变量并重复实验。

## 三、本机环境与重要路径

| 项目 | 当前记录 |
|---|---|
| 宿主机 | Linux，约 15 GiB 内存；使用 Podman |
| GPU | AMD Radeon RX 550，显存 4 GiB；容器内 Vulkan 已识别 |
| 交换空间 | 曾启用额外 8 GiB swap；重启后需用 `swapon --show` 确认 |
| 容器 | `van3twin-carla`；原 SUMO 环境容器为 `van3twin-gui` |
| 容器操作系统 | Ubuntu 22.04 |
| CARLA | 0.9.12，位于容器 `/workspace/CARLA_0.9.12` |
| OpenCDA | 容器 `/home/sim/OpenCDA`，使用 conda 环境 `msvan3t_carla`，Python 3.7.10 |
| ns-3 项目 | 容器 `/home/sim/VaN3Twin/ns-3-dev` |
| 三维场景 | OpenCDA `ms_van3t_example`，使用 Town06 |
| SUMO | 1.18.0，位于容器 `/home/sim/venvs/sumo118` |
| CARLA 日志目录 | 容器 `/workspace/results/carla-experiment` |
| `/workspace` 宿主机对应目录 | `/home/zxp/Documents/Codex/2026-10-25/https-github-com-drivex-devs-van3twin/work` |

**备份要点：** Podman 镜像提交不包含 `/workspace` 绑定挂载目录的内容。因此除了保存镜像，还要单独备份宿主机的 `work` 目录，其中有 CARLA 文件、额外地图和共享日志。容器中的源码、配置和 conda 环境由镜像或容器保存；两者都需要保留。不要删除现有容器，直到确认备份完整。

## 四、三维联动：下次如何重新运行

以下按现有 `van3twin-carla` 容器、当前桌面登录会话和已安装环境编写。一次只启动一套 CARLA 和 OpenCDA。若容器在运行，可直接进入；若处于停止状态，先启动。

### 4.1 宿主机：检查容器、显示与内存

```bash
podman ps -a --format 'table {{.Names}}\t{{.Status}}'
printf 'DISPLAY=%s\nXAUTHORITY=%s\n' "$DISPLAY" "$XAUTHORITY"
free -h
swapon --show
```

容器没运行时，在宿主机执行：

```bash
podman start van3twin-carla
```

登录桌面重启后，X11 授权可能发生变化。现有容器使用宿主机共享文件 `work/van3twin-carla.xauth`，可在宿主机刷新：

```bash
VAN3TWIN_CARLA_XAUTH='/home/zxp/Documents/Codex/2026-10-25/https-github-com-drivex-devs-van3twin/work/van3twin-carla.xauth'

touch "$VAN3TWIN_CARLA_XAUTH"
chmod 600 "$VAN3TWIN_CARLA_XAUTH"
xauth -f "$XAUTHORITY" nlist "$DISPLAY" \
  | sed 's/^..../ffff/' \
  | xauth -f "$VAN3TWIN_CARLA_XAUTH" nmerge -

test -s "$VAN3TWIN_CARLA_XAUTH" && echo 'XAUTH_OK'
```

此步骤假定当前容器仍绑定该授权文件，且当前桌面具有可用的 `DISPLAY` 和 `XAUTHORITY`；如果刷新后仍不能显示，应检查容器的挂载及显示变量。不要把空文件检查通过当成图形已经可用的证明。

**内存提醒：** 之前 CARLA 一次以 137 退出，内核日志证实是宿主机 OOM。重跑前尽量关闭占内存的应用，并检查可用内存与 swap；swap 可以缓解压力，但不能保证 CARLA 一定不会再次被杀死。

### 4.2 准备三个容器终端

分别打开三个宿主机终端，并在每个终端输入：

```bash
podman exec -it --user sim van3twin-carla bash
```

下文称它们为 A、B、C。运行前可在宿主机查看是否已有旧进程，以避免重复启动：

```bash
podman top van3twin-carla pid state etime args
```

如果已有 CARLA 或 OpenCDA 在运行，先确认它们是否属于上一轮实验。要开始全新的实验时，先停止 OpenCDA，再关闭 CARLA，检查旧进程已退出后重新启动。

### 4.3 终端 A：启动 CARLA

在**容器终端 A**执行：

```bash
cd /workspace/CARLA_0.9.12
export XDG_RUNTIME_DIR=/tmp/runtime-sim
mkdir -p "$XDG_RUNTIME_DIR" /workspace/results
chmod 700 "$XDG_RUNTIME_DIR"
set -o pipefail

./CarlaUE4.sh \
  -quality-level=Low \
  -windowed -ResX=800 -ResY=600 \
  -nosound \
  2>&1 | tee /workspace/results/carla-session.log

printf 'CARLA_EXIT=%s\n' "${PIPESTATUS[0]}"
```

等待三维窗口显示并完成加载，保持窗口打开。正常运行时，上述终端会被 CARLA 占用；`CARLA_EXIT` 在 CARLA 退出后才会显示。本机 OpenCDA 场景会加载 Town06，先不要额外重复启动或手动加载一遍。

### 4.4 终端 B：启动 OpenCDA

在**容器终端 B**执行：

```bash
source /home/sim/miniforge3/etc/profile.d/conda.sh
conda activate msvan3t_carla

export CARLA_HOME=/workspace/CARLA_0.9.12
export CARLA_VERSION=0.9.12
export SUMO_HOME=/home/sim/venvs/sumo118/lib/python3.10/site-packages/sumo

cd /home/sim/OpenCDA
set -o pipefail

python -u opencda.py \
  -t ms_van3t_example \
  -v 0.9.12 \
  2>&1 | tee /workspace/results/opencda-session.log

printf 'OPENCDA_EXIT=%s\n' "${PIPESTATUS[0]}"
```

等待日志出现 `OpenCDA Control Interface running on localhost:1337` 和 `Server ready`，然后继续。OpenCDA 在前台运行时，此终端不会返回提示符。若出现 Qt 的 `xcb` 插件错误，需要重新检查之前修复过的图形依赖和环境，不能把它当成已就绪。

### 4.5 终端 C：选择一套 ns-3 通信示例

每次只执行下面两段中的**一段**。跑另一种技术前，建议完整停止上一轮 OpenCDA 和 CARLA，再按 A → B → C 的顺序启动，以便形成独立记录。每次启动后的车辆 ID、实际车辆轨迹或装备集合可能发生变化。

**共同准备：**

```bash
cd /home/sim/VaN3Twin/ns-3-dev
mkdir -p /workspace/results/carla-experiment
export LD_LIBRARY_PATH="$PWD/build/lib${LD_LIBRARY_PATH:+:$LD_LIBRARY_PATH}"
set -o pipefail

ls -l CARLA-OpenCDA.conf
```

两个示例都从 `CARLA-OpenCDA.conf` 读取 OpenCDA、CARLA 和 Python 路径；需在 ns-3 目录执行。当前已验证容器还包含手动启动模式相关的源码配置。若从更早的镜像或原始源码重建，必须先核实配置与手动启动模式，不能假设该修改已存在。

**方案 A：802.11p。**

```bash
run_prefix="/workspace/results/carla-experiment/carla-80211p-$(date +%Y%m%d-%H%M%S)"

./build/src/automotive/examples/ns3-dev-v2v-carla-80211p-optimized \
  --opencda-config=ms_van3t_example \
  --carla-manual=true \
  --opencda-manual=true \
  2>&1 | tee "${run_prefix}.log"

ns3_exit=${PIPESTATUS[0]}
printf 'NS3_EXIT=%s\nLOG_FILE=%s\n' "$ns3_exit" "${run_prefix}.log"
```

**方案 B：NR-V2X。**

```bash
run_prefix="/workspace/results/carla-experiment/carla-nrv2x-$(date +%Y%m%d-%H%M%S)"

./build/src/automotive/examples/ns3-dev-v2v-carla-nrv2x-optimized \
  --opencda-config=ms_van3t_example \
  2>&1 | tee "${run_prefix}.log"

ns3_exit=${PIPESTATUS[0]}
printf 'NS3_EXIT=%s\nLOG_FILE=%s\n' "$ns3_exit" "${run_prefix}.log"
```

NR-V2X 的手动服务模式已在本机经过源码调整；其原始示例不能直接假定支持上面 802.11p 的手动模式命令行参数。默认仿真时间为 20 秒；实际等待时间受机器性能影响。

**检查结果：**

```bash
grep -E 'CAM-SENT|CPM-SENT|Time: 19.95' "${run_prefix}.log" | tail -n 30
```

确认车辆运动、出现通信汇总、ns-3 返回 `NS3_EXIT=0`。其中 `NS3_EXIT` 来自 shell，并未写进上面的 ns-3 日志文件；如果需要完整留档，可将终端输出单独记录。日志与之前的文件都位于宿主机绑定目录，不依赖 `podman commit` 保存。

### 4.6 停止与常见问题

完成实验后，先在 OpenCDA 终端按 `Ctrl+C`，再正常关闭 CARLA 窗口；用 `podman top` 确认进程退出。`bind: Address already in use` 通常表示端口已被占用，应先查现有进程，避免重复开一个 CARLA。不要凭旧 PID 直接杀进程。

CARLA 客户端超时不一定是网络设置问题：应先确认 CARLA 进程是否仍存在、窗口是否响应，并结合内存、swap 和容器日志排查。之前出现过 CARLA 进程被 OOM 终止，随后 OpenCDA 也出现超时。

## 五、已经记录的实验结果

### 5.1 SUMO + ns-3：V2I 速度建议

一次 802.11p V2I 运行中，23 dBm 条件下曾记录平均 PRR `0.332076`、平均时延 `0.18338 ms`，ns-3 与 SUMO 退出状态均为 0。车辆日志显示 CAM 发送和 DENM 接收；关闭 CAM 的一次对照中，车辆记录显示 CAM 发送和 DENM 接收均为 0。

在已完成的单车 `veh5` 轨迹图中，建议速度设为 25 km/h 时，速度多数时间接近 25 km/h；改为 40 km/h 后，多数时间接近 40 km/h；未启用 CAM 的对照轨迹变化更大。这说明本次样本中通信与应用控制能够影响车辆速度，但仍受道路、其他车辆及车辆动力学影响。

在 0 dBm 的一次实验中，`veh5` 的控制事件日志记录了 DENM 接收后上限设为 40 km/h，以及接收超时后上限恢复至 75 km/h。此例帮助解释应用控制和实际速度的关系；并非每一次速度下降都可以直接归因于消息接收。

曾构造 10 车与 20 车的扩展场景，对共同的 10 辆车先分别计算每车均速、再取平均：10 车为 `39.98 km/h`，20 车为 `37.92 km/h`。这些是本次自建场景的一次对比，不应描述成官方原始场景或普遍规律。

### 5.2 SUMO + ns-3：紧急车辆提醒

观察到跟踪的紧急车辆 `veh2` 附近普通车辆变色和让行。一次运行中的汇总如下：

| 通信示例 | 平均 PRR（日志值） | 平均时延（ms） | ns-3 / SUMO 退出 |
|---|---:|---:|---|
| 802.11p | 0.922995 | 0.195262 | 0 / 0 |
| LTE-V2X | 0.986544 | 16.2784 | 0 / 0 |
| NR-V2X | 0.98204 | 12.2898 | 0 / 0 |

这些是分别运行的单次日志结果，不能仅凭此表断言某一技术普遍更优；必须确认参数、接收范围、随机性、消息与统计口径相同，并进行重复实验。数值按日志原样记录，不额外推断其精确统计定义。

### 5.3 CARLA + OpenCDA：802.11p 与 NR-V2X 功能验证

保存的两份日志：

- `carla-80211p-20261028-172539.log`：802.11p。
- `carla-nrv2x-20261029-123754.log`：NR-V2X。

从日志中每个节点的 `INFO` 汇总行相加得到：

| 指标 | 802.11p 一次运行 | NR-V2X 一次运行 |
|---|---:|---:|
| 有汇总记录的节点数 | 14 | 18 |
| CAM 发送数之和 | 1051 | 1260 |
| CAM 接收数之和 | 1208 | 20038 |
| CPM 发送数之和 | 946 | 1025 |
| CPM 接收数之和 | 2130 | 16832 |

两轮都记录到 CAM 和 CPM 的发送及接收；NR-V2X 结束时日志出现 `Time: 19.95`，用户观察到车辆运动。每行数值相加仅用于说明日志中存在消息交换。无线广播中一条发送可能被多个车辆接收，因此**接收总数除以发送总数不是 PRR**。

两次运行虽然采用同一个 OpenCDA 场景配置，但并非严格控制变量实验：示例源码的默认通信设备装备率分别为 802.11p 的 0.7 和 NR-V2X 的 0.5，实际装备车辆集合也可能不同；场景配置相同不保证每次实际轨迹和随机过程完全相同。NR 日志还发现两条显示内容相同的 CAM 接收记录，是否为重复接收仍需核验。因此不能从这组计数得出 NR-V2X 通信性能更好的结论。

示例里的 `Avg. Accuracy` 是程序内部针对感知对象的特定计算结果，不能直接作为网络 PRR 或通用目标检测准确率。当前不把它用于跨技术性能结论。

### 5.4 可视化图像

宿主机 `work/results` 下已有这些图，可根据组会需要选择：

- `veh5-speed-25-40-off.png`：不同速度建议和关闭 CAM 的速度轨迹。
- `veh5-power-comparison.png`：一个车辆在不同发射功率下的速度轨迹。
- `veh5-control-events.png`：DENM 接收、超时与速度的时序关系。
- `veh8-10-vs-20.png`：自建 10 车与 20 车场景的单车轨迹。

图像展示的是相应的单次实验和单车样本，汇报时应同时说明设置和局限。

## 六、组会可以怎样讲

建议按以下顺序组织，避免一开始陷入安装细节。

1. **目标与问题。** 复现车联网数字孪生平台，验证车辆运动、协同驾驶和通信仿真的联动；问题是如何从可视化的交通行为追溯到通信消息和控制行为。
2. **系统架构。** 解释 CARLA、OpenCDA、ns-3 分别负责什么，以及 SUMO 路线与 CARLA 路线的区别。
3. **复现路线。** 先 SUMO + ns-3，验证车路通信与速度建议；再扩展到紧急车辆让行和不同通信技术；最后引入 CARLA + OpenCDA 完成三维联动。
4. **可展示的证据。** SUMO 车辆变色和让行；`veh5` 速度图及 DENM 事件；CARLA 三维车辆运动；两份 CARLA 日志中的 CAM/CPM 收发与 ns-3 正常退出。
5. **排错经验。** 旧版 SUMO GUI 在联动退出时异常，升级至 1.18 并修复关闭流程后双方退出码为 0；CARLA 曾因内存不足被 OOM 终止，增加 swap 后继续运行；还处理过 OpenCDA Qt 环境与 CARLA 重复启动占用端口问题。关闭流程的具体代码差异以当前容器源码为准。
6. **结果边界。** 当前是场景运行和功能验证；不同技术日志的节点数、设备装备率和实际轨迹不同，不能直接做公平性能排名。
7. **下一步。** 如需研究通信性能，统一场景及设备配置、记录随机种子与实际装备车辆，核实 PRR/时延统计口径，重复实验并汇报波动；如需研究感知，可先核对感知指标定义，再设计受控对照。

可直接口头使用的一段总结：

> 我们先在 SUMO 与 ns-3 环境中验证了车路消息对车辆速度和让行行为的影响，随后完成了 CARLA、OpenCDA 与 ns-3 的三维联动，并分别跑通 802.11p 和 NR-V2X 示例。日志中能看到 CAM 与 CPM 的收发，三维场景中的车辆也能运动。现阶段的结果证明系统具备联动运行能力；通信技术之间的性能比较还需要统一条件、核实统计方法并重复实验。

## 七、待验证事项与备份

- 最新为 NR-V2X 增加的 `--csv-log` 是为了诊断可能重复的 CAM，属于额外观测修改，已编译成功。`work/results/carla-experiment/cam-diagnostic` 中已有一轮 CSV 与日志文件，但当前整理依据中没有该轮明确的退出状态及完整分析，不将其视为已验证的重复接收结论。
- CSV 每个文件对应一个接收者；其中发送者和 CAM 生成时间有助于定位重复候选。`messageId` 表示消息类型，不能直接当作唯一消息编号。需要结合记录字段及必要时的完整消息内容判断。
- 若要采集 PRR，先核实 CARLA 示例中统计模块与应用的连接及去重口径，不能仅凭打开开关或收发总数就宣称得到可靠 PRR。
- 镜像 `carla-opencda-80211p-nrv2x-verified` 是 CSV 修改前的节点；如需保存修改后的容器，可在宿主机自定一个新标签执行 `podman commit`。镜像仍不包含 `/workspace`，必须另外备份宿主机 `work` 目录。
- 重新运行可能因车辆 ID、随机过程、运行参数或环境变化产生不同数值；请给每次实验保留时间、场景、源码/镜像版本、命令、日志及退出码。
