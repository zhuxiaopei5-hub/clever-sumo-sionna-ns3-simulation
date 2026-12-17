# VaN3Twin 完整手动复现指南与源码说明

> 仓库版请先查看[复现入口](./README.md)。文中宿主机路径沿用原实验记录，在新机器上请将项目根目录改为克隆后的 `复现/` 目录。

核对日期：2026-11-15。本文面向这台已经完成复现的 Linux 主机，给出可手动执行的运行、分析、绘图和验收步骤，并解释代码的调用关系。主实验是论文 IV-B 的 **SUMO + ns-3 + Sionna RT 联合仿真**；CARLA/OpenCDA 属于早期功能验证，见附录。

**当前权威结果是修正后的两场景、A3/B/C、3 个种子、50 秒、最大 5 次交互，共 18 次运行。历史结果已经封存，本指南的复跑命令写入全新目录。** 原始场景、部分统计口径及运行中的 RT 自动恢复仍限制论文数值的一致性；“跑通并完成机制对照”不等于严格重现作者全部数值。

## 1. 阅读顺序与目录约定

已有环境想尽快开始：依次执行第 3、4、5 节。完整重跑看第 6 节，分析和图表看第 7—9 节。改代码前先看第 11—14 节。换机器看第 15 节。

本文命令块前标为“宿主机”的就在 Linux 主机终端运行；`podman exec` 后的命令由容器执行。命令中不包含提示符，不要自行把宿主机路径填入容器。

| 名称 | 真实位置 | 含义 |
|---|---|---|
| 项目根 P | `/home/zxp/Documents/Codex/2026-10-25/https-github-com-drivex-devs-van3twin` | 文档与持久化实验文件 |
| 挂载目录 | 宿主机 `P/work` ↔ 容器 `/workspace` | 脚本、场景、日志和结果共享，容器镜像不包含这部分 |
| 本轮目录 F | 宿主机 `P/work/ivb/ivb-fixed` ↔ 容器 `/workspace/ivb/ivb-fixed` | 修复后正式实验的入口 |
| 实际编译树 | 每个容器内 `/home/sim/VaN3Twin/ns-3-dev` | 真正被编译和执行的 C++ 源码；三个容器各有一份 |
| 实际程序 | 容器内 `…/ns-3-dev/build/src/automotive/examples/ns3-dev-v2v-coexistence-80211p-nrv2x-optimized` | 驱动器直接执行的二进制 |
| 最终补丁源码导出 | [F/patched-source](./work/ivb/ivb-fixed/patched-source) | 最后一次修复涉及的 7 个 C++/头文件；用于阅读和核对，不是完整可编译项目 |
| 核心源码只读参考 | [F/source-reference/ns-3-dev](./work/ivb/ivb-fixed/source-reference/ns-3-dev) | 从实际容器导出的55 个核心源码；不是完整可编译树，见[source-reference/manifest.json](./work/ivb/ivb-fixed/source-reference/manifest.json) |
| 早期仓库快照 | [work/source/VaN3Twin-master](./work/source/VaN3Twin-master) | 上游项目下载快照，不等于最后实际编译树 |
| 仓库版源码 | [ivb-code-export/ns-3-dev](./ivb-code-export/ns-3-dev) | 仓库版已替换为与正式运行 55 份核心源码一致的快照，results 目录保留历史数据 |
| 历史第一轮 | [work/ivb/runs](./work/ivb/runs) | 早期 A/A2/A3/B/C、3 次交互等实验 |
| 历史诊断轮 | [work/ivb/dr](./work/ivb/dr) | 旧干扰/解码/遮挡诊断；包含后来发现的重复注入问题 |
| 本轮权威原始数据 | [压缩包](./evidence/) | `native-d5` 和 `urban-nlosv-d5` 下的 18 次正式运行 |
| 本轮权威统计 | [F/results](./work/ivb/ivb-fixed/results) | 六对 B/C 分析、两张主图、最终核验 |

建议在每个宿主机终端先设置以下变量。`VAN3TWIN_PROJECT` 和 `IVB_FIXED` 均为宿主机路径：

```bash
# 从仓库的复现目录执行
export VAN3TWIN_PROJECT="$PWD"
export IVB_FIXED="$VAN3TWIN_PROJECT/work/ivb/ivb-fixed"
```

## 2. 系统怎样联动：TraCI 与 Sionna 是两条链路

```text
run_diagnostics.py
  ├─ 启动 sionna_proxy.py → sionna_server.py → 上游 sionna_v1_server_script.py
  └─ 启动 ns-3 共存示例
        ├─ TraCIClient ──TCP/TraCI 二进制协议，端口3400── SUMO
        │    SUMO产生车辆位置、朝向、速度；ns-3把车绑定到通信节点
        ├─ SionnaConnectionHandler ──UDP文本请求，端口8103── 代理
        │                                                       └─UDP 8104── RT服务
        └─ CAM/CPM → 无线MAC/PHY → 共存干扰 → 接收、SINR、PRR、诊断CSV

离线：analyze_fixed.py + summarize_blockage.py → summary.json/CSV/Markdown
      plot_fixed.py → PNG + SVG + 图表样本数JSON
```

TraCI 是 SUMO 的远程控制接口，其消息按二进制格式编码，通过 TCP 发送；它不是无线通信协议，也不承担射线追踪。C++ 的 `sumo-TraCIAPI` 负责查询车辆和推进仿真，`sumo-storage` 编解码字段，`sumo-socket` 收发字节。示例使用 `SynchInterval=0.01 s`、固定 SUMO seed 10；SUMO 路网和配置共同决定交通。

RT 链路是另一套 UDP 请求/响应。`LOC_UPDATE` 更新车辆状态，`CALC_REQUEST_PATHGAIN`、`CALC_REQUEST_DELAY` 查询传播参数。ns-3 阻塞等待 RT 回复，故仿真 50 秒可能消耗数小时真实时间。代理监听 8103，把请求转发到 8104；服务崩溃或超时后重启服务，重放已知车辆位置，再重试待处理请求。它不把失败改成解析传播。恢复会清空缓存，可能改变3 m阈值内的位置应用状态与后续求解结果；RT配置种子仍为42，不能无依据称为切换了随机种子。必须保留 `restarts.txt`。

同一容器同一时刻只运行一次实验：3400、8103、8104 都固定。不同容器有各自网络命名空间，可以三路并行。仅看到 Python 进程不能判定有实验在跑，应检查进程完整参数与本次输出目录。

## 3. 已验证环境及启动检查

### 3.1 环境版本

以下版本来自现存主容器只读检查，以及正式运行元数据：

| 项目 | 实际使用 |
|---|---|
| 容器 OS | Ubuntu 22.04.5 LTS |
| C++ 编译器 / CMake | GCC/G++ 11.4.0 / CMake 3.22.1，release 构建 |
| 容器系统 Python | 3.10.12，用于驱动脚本 |
| SUMO | 1.18.0，`/home/sim/venvs/sumo118/bin/sumo` |
| Sionna / Mitsuba / Dr.Jit | 1.0.1 / 3.6.2 / 1.0.3 |
| NumPy / Matplotlib / TensorFlow | 1.26.4 / 3.10.9 / 2.15.1 |
| RT Python | `/home/sim/venvs/sionna101/bin/python` |
| RT 后端 | LLVM CPU，`llvm_ad_mono_polarized`，LLVM 14；本轮没有 NVIDIA GPU 加速 |
| 并行度 | 3 个容器，每个 RT 进程使用 4 个 Dr.Jit 线程 |
| ns-3 版本标识 | 实际树 `VERSION` 仅写 `3-dev`；上游构建脚本使用 `ns-3-dev-v2x-v0.2` 与 `nr-v2x-dev`，不能把它当成当前普通 ns-3 发行版 |

主容器基于 `localhost/van3twin-ready:ivb-base`，最终源码修复位于现存容器的可写层；镜像标签本身不能证明已经包含本轮修复。另有 `ivb-built` 等旧镜像，不能直接视为本轮最终版本。

### 3.2 宿主机检查与启动

```bash
podman ps -a --format 'table {{.Names}}\t{{.Status}}'
podman start van3twin-ivb van3twin-ivb-b van3twin-ivb-c
podman top van3twin-ivb pid state etime args
podman top van3twin-ivb-b pid state etime args
podman top van3twin-ivb-c pid state etime args
```

正式分工：`van3twin-ivb` 跑 B，`van3twin-ivb-c` 跑 C，`van3twin-ivb-b` 跑 A3。此分工是调度约定，容器名字里的 `-b` 并不代表其配置必须是 B。

检查容器挂载、工作目录、程序和运行库：

```bash
podman inspect van3twin-ivb --format '{{.Config.WorkingDir}} {{json .Mounts}}'
podman exec van3twin-ivb test -x /home/sim/VaN3Twin/ns-3-dev/build/src/automotive/examples/ns3-dev-v2v-coexistence-80211p-nrv2x-optimized
podman exec van3twin-ivb /home/sim/venvs/sumo118/bin/sumo --version
podman exec van3twin-ivb /home/sim/venvs/sionna101/bin/python -m pip show sionna mitsuba drjit
```

本轮二进制 SHA-256 为：

```text
c11731e638c90784d9d61d339c1e18f4987bfd2da747b7dc4651d9747e2db105
```

```bash
for ivb_container in van3twin-ivb van3twin-ivb-b van3twin-ivb-c; do
  podman exec "$ivb_container" sha256sum /home/sim/VaN3Twin/ns-3-dev/build/src/automotive/examples/ns3-dev-v2v-coexistence-80211p-nrv2x-optimized
done
```

哈希相同可确认当前二进制相同；正式参数比较还需要 `metadata.json` 中的运行库、输入场景和脚本哈希。重新编译后的哈希受构建环境影响，不能单凭哈希不同断言物理模型不同。

宿主机运行分析脚本用 `python3`。本机宿主机可运行全部脚本；`status.py` 最后一行使用较新 f-string 语法，不适合直接放到容器 Python 3.10 下执行，且它固定读取权威目录。新复跑的进度使用第 6 节的独立检查命令。

## 4. 配置、参数与场景：先知道自己跑的是什么

| 组别 | 共存干扰 | LOS 来源 | 功率、传播时延和相关传播计算 | 本轮定位 |
|---|---|---|---|---|
| A3 | 关闭 | Sionna RT | ns-3 解析模型；`VAN3TWIN_LOS_ONLY=1` | 无共存基线 |
| B | 开启 | Sionna RT | ns-3 解析模型；`VAN3TWIN_LOS_ONLY=1` | 加入共存的解析传播配置 |
| C | 开启 | Sionna RT | 使用 Sionna 的完整传播接口 | VaN3Twin 完整配置 |
| A2 | 开启 | 原解析模型 | 原解析模型 | 仅用于短边界、观测开关对照，非本轮主图三配置 |

A3、B 同样需要 RT 服务来提供 LOS，因此也会执行最大 5 次交互的射线求解；没有实现只计算 LOS 的加速器。A/B/C 的命名是本地实验约定；应同时写出配置含义，不能只写字母。

| 参数 | 本轮实际值与说明 |
|---|---|
| 规模 / 技术分配 | 20 车，奇数 `vehN` 为 NR-V2X，偶数为 DSRC，各 10 车 |
| 时长 / ns-3运行编号 | 50 秒；`--RngRun=1,2,3`；SUMO seed 固定 10，RT PathSolver seed 沿用服务端默认 42，三种子不是三个独立交通/RT采样场景 |
| 最大射线交互次数 | `--depth 5`，包含反射、漫反射、折射配置；不是“5条路径” |
| 频率 / 带宽 | NR、Wi-Fi、RT 均 5.9 GHz；带宽 10 MHz |
| 功率 / Wi-Fi 灵敏度 | 30 dBm / −93 dBm；NR 保留原 `MaxLossDb=120` 传播过滤，不能称 NR 也设了 −93 dBm 灵敏度 |
| Wi-Fi | 802.11p，3 Mbit/s；实际信道设置 `{180,10,BAND_5GHZ,0}` 并在运行时断言检查 |
| NR | numerology 2，MCS 14，预留周期 20 ms，PSSCH 最大发送次数 3，最大预留资源数 3 |
| NR 传播场景 | 仓库示例的 `V2V_Highway`；未依据城市场景文字擅自换成 Urban |
| 感知 | 关闭；保留 −128 dBm 的 PSSCH RSRP 参数。论文“21 dB”歧义尚未解决 |
| SINR 判据 | 10 dB 的二值对照；实际 PHY 解码结果单独计算，二者不是同一个指标 |
| RT 天线 | 各向同性、垂直极化；普通车天线 1.8 m |
| RT 位置缓存 | 3 m 阈值，不是每 0.01 秒都重新求解场景 |
| RT 采样 | 每源 10000 采样、最多 10000 路径；论文未公开对应采样值 |
| 时间限制 | 单次驱动默认 14400 秒真实时间（4 小时），不是仿真时间 |

两份场景分别报告，不合并平均：

- `native-d5`：仓库原 20 车城市场景；保留原网格与坐标约定。
- `urban-nlosv-d5`：同一静态拓扑的混合车流变体。普通车 5×1.8×1.5 m；预先固定 `veh2/8/14/20` 为 7×2.4×3 m 高车身车辆，它们的天线为 3.3 m；其余 1.8 m。车身为金属长方体，静态对象统一混凝土。SUMO 位置是车头中心，RT 车身向后移半车长，天线保持车头上方。

高车身变体用于验证车辆遮挡机制，不宣称是作者未公开的精细车型、原始地图或完整交通输入。这里只改变SUMO/RT尺寸和天线，示例的消息服务站类型仍沿用 `StationType_passengerCar`，没有声称完成全部卡车感知/驾驶模型。构造器可把它重新生成到新位置：

```bash
python3 "$IVB_FIXED/make_urban_nlosv.py" "$IVB_FIXED/manual-scene-copy"
```

该命令要求输出目录不存在；本轮正式运行直接使用已封存的 `scene-inputs/urban-nlosv`，无需重新生成。

## 5. 最短路径：先独立跑一次 8 秒 C 组

本节只验证当前工具链是否能完成，不用 8 秒结果解释 PRR，也不覆盖已有结果。

**宿主机：创建本次复跑的唯一目录。** 后续各节沿用同一终端中的这四个变量；新开终端需重新设置为同一批次。创建批次失败时命令会退出当前shell，重新开终端后换一个新的 `IVB_REPLAY_ID`。

```bash
export IVB_REPLAY_ID="manual-$(date +%Y%m%d-%H%M%S)"
export IVB_REPLAY_ROOT="$IVB_FIXED/manual-reruns/$IVB_REPLAY_ID"
export IVB_REPLAY_CONTAINER_ROOT="/workspace/ivb/ivb-fixed/manual-reruns/$IVB_REPLAY_ID"
mkdir -p "$IVB_FIXED/manual-reruns"
mkdir "$IVB_REPLAY_ROOT" || { echo '批次目录已存在或创建失败，请换新名称'; exit 1; }
printf '本次输出：%s\n容器路径：%s\n' "$IVB_REPLAY_ROOT" "$IVB_REPLAY_CONTAINER_ROOT"
```

确认 `van3twin-ivb-c` 空闲后，在宿主机执行：

```bash
podman exec van3twin-ivb-c python3 /workspace/ivb/ivb-fixed/run_diagnostics.py \
  C "$IVB_REPLAY_CONTAINER_ROOT/smoke/C-seed1" \
  --sim-time 8 --seed 1 --depth 5 --limit 14400
```

驱动会设置 CPU 后端、SUMO 1.18、正确天线高度、LOS 修正、统一频率及诊断目录，自动启动代理和服务，完成后仅停止自己创建的进程。看到 JSON 中 `exit_code: 0`，并同时满足以下检查，才算短跑通过：

```bash
test -f "$IVB_REPLAY_ROOT/smoke/C-seed1/DONE"
python3 - "$IVB_REPLAY_ROOT/smoke/C-seed1/metadata.json" <<'PY_META'
import json,sys
m=json.load(open(sys.argv[1]))
print({k:m[k] for k in ('case','seed','sim_time','depth','exit_code','wall_seconds')})
assert m['exit_code']==0 and m['depth']==5
PY_META
rg 'Simulation time:' "$IVB_REPLAY_ROOT/smoke/C-seed1/ns3.log"
```

若需要单个正式 B/C 对照，改成 50 秒，在新分组 `one-native` 下依次跑同一 seed 的 A3、B、C：

```bash
for ivb_case in A3 B C; do
  podman exec van3twin-ivb python3 /workspace/ivb/ivb-fixed/run_diagnostics.py \
    "$ivb_case" "$IVB_REPLAY_CONTAINER_ROOT/one-native/$ivb_case-seed1" \
    --sim-time 50 --seed 1 --depth 5 --limit 14400 || break
done
```

该循环串行占用同一个容器。中断后不要删除旧日志；若已有 `FAILED` 或部分数据，给新尝试换一个分组名。驱动拒绝覆盖不完整目录；已完成且核心参数、二进制匹配的目录会返回 `reused_completed_run`。`flock` 锁失败通常表示该容器已有实验占用。

## 6. 完整 18 组安全重跑到新目录

**不要直接运行现有 `run_matrix.py` 或旧 `run_matrix_fixed.sh` 来创建新批次。** 前者固定写权威 `F/runs/native-d5`、`urban-nlosv-d5`；后者属于旧 3 次交互流程。这里创建一个只改变输出根目录的调度脚本，物理驱动和输入仍使用本轮验证版本。

### 6.1 宿主机创建本批次调度脚本

沿用第 5 节变量。该脚本只写入新的 `manual-reruns/本批次/`：

```bash
cat > "$IVB_REPLAY_ROOT/manual_matrix.py" <<'PY_MATRIX'
import argparse
from pathlib import Path
import subprocess
import sys

p=argparse.ArgumentParser()
p.add_argument('case',choices=['A3','B','C'])
p.add_argument('output_root',type=Path)
a=p.parse_args()
fixed=Path('/workspace/ivb/ivb-fixed')
for group,project in [('native-d5',None),
                      ('urban-nlosv-d5',fixed/'scene-inputs/urban-nlosv')]:
    for seed in (1,2,3):
        command=[sys.executable,str(fixed/'run_diagnostics.py'),a.case,
                 str(a.output_root/group/f'{a.case}-seed{seed}'),
                 '--sim-time','50','--seed',str(seed),'--depth','5','--limit','14400']
        if project is not None:
            command+=['--project',str(project)]
        subprocess.run(command,check=True)
PY_MATRIX
```

### 6.2 在三个宿主机终端分别启动

在三个终端设置相同的 `IVB_REPLAY_CONTAINER_ROOT`，把第 5 节打印的完整路径原样填入，确保同一批次。不要在不同终端重新运行日期命令生成三个不同 ID。

**终端 1：B。**

```bash
podman exec van3twin-ivb python3 \
  "$IVB_REPLAY_CONTAINER_ROOT/manual_matrix.py" B "$IVB_REPLAY_CONTAINER_ROOT"
```

**终端 2：C。**

```bash
podman exec van3twin-ivb-c python3 \
  "$IVB_REPLAY_CONTAINER_ROOT/manual_matrix.py" C "$IVB_REPLAY_CONTAINER_ROOT"
```

**终端 3：A3。**

```bash
podman exec van3twin-ivb-b python3 \
  "$IVB_REPLAY_CONTAINER_ROOT/manual_matrix.py" A3 "$IVB_REPLAY_CONTAINER_ROOT"
```

每个容器顺序执行六次，两场景×三种子。原批次每次50仿真秒实测约49.5—78.3分钟，三路并行完成18次约6—7小时；新批次耗时随负载与恢复变化。这两组原始日志合计约3 GiB，复跑前应为新数据另留空间。保持终端或 `tmux` 会话；关闭主机休眠。原正式批次的真实运行耗时写在各次 `metadata.json/wall_seconds`，RT 工作量会随场景和恢复变化，不能把 50 秒当作墙钟耗时。

### 6.3 查看新批次进度

宿主机执行以下只读命令。它不依赖原 `status.py` 的硬编码目录：

```bash
python3 - "$IVB_REPLAY_ROOT" <<'PY_PROGRESS'
from pathlib import Path
import json,sys,time
root=Path(sys.argv[1]);done=0
for group in ('native-d5','urban-nlosv-d5'):
    for seed in (1,2,3):
        for case in ('A3','B','C'):
            d=root/group/f'{case}-seed{seed}'
            state='DONE' if (d/'DONE').exists() else 'FAILED' if (d/'FAILED').exists() else 'running' if (d/'metadata.json').exists() else 'pending'
            done+=state=='DONE'
            h=d/'HEARTBEAT'
            age=f'{time.time()-h.stat().st_mtime:.0f}s' if h.exists() else '-'
            print(f'{group}/{case}-seed{seed}: {state}, heartbeat_age={age}')
print(f'DONE {done}/18')
PY_PROGRESS
```

`HEARTBEAT` 表示驱动仍存活，不代表 RT 每秒都有进展；停在一个很重的求解请求时还要看 `server-N.log` 和 CPU。分析命令只在相应 B/C 都有 `DONE` 后执行。A3 完成前不能生成完整三配置主图。

## 7. 手动分析：从原始日志得到可核查指标

### 7.1 单对 B/C 分析

以第 5 节 `one-native` 为例：

```bash
python3 "$IVB_FIXED/analyze_fixed.py" \
  "$IVB_REPLAY_ROOT/one-native/B-seed1" \
  "$IVB_REPLAY_ROOT/one-native/C-seed1" \
  --output "$IVB_REPLAY_ROOT/results/one-native-seed1"

python3 "$IVB_FIXED/summarize_blockage.py" \
  "$IVB_REPLAY_ROOT/one-native/C-seed1" \
  --output "$IVB_REPLAY_ROOT/results/one-native-seed1"

python3 "$VAN3TWIN_PROJECT/work/ivb/analyze.py" \
  "$IVB_REPLAY_ROOT/one-native" \
  > "$IVB_REPLAY_ROOT/results/one-native-reception.md"
```

`analyze_fixed.py` 会读取底层 `analyze_diagnostics.py`：先根据实际节点绑定修正 TxTracker 的日志标签，再检查物理派发和输入兼容性；严格同时刻事件、逻辑消息、SINR 阈值与实际解码分别计算。日志标签转换仅发生于读取 `interference.csv`，不重写原始数据；具体映射保存在结果审计字段。

### 7.2 完整六对分析与两份接收层统计

**宿主机：**

```bash
mkdir -p "$IVB_REPLAY_ROOT/results"
for ivb_group in native-d5 urban-nlosv-d5; do
  for ivb_seed in 1 2 3; do
    python3 "$IVB_FIXED/analyze_fixed.py" \
      "$IVB_REPLAY_ROOT/$ivb_group/B-seed$ivb_seed" \
      "$IVB_REPLAY_ROOT/$ivb_group/C-seed$ivb_seed" \
      --output "$IVB_REPLAY_ROOT/results/$ivb_group-seed$ivb_seed" || break 2
    python3 "$IVB_FIXED/summarize_blockage.py" \
      "$IVB_REPLAY_ROOT/$ivb_group/C-seed$ivb_seed" \
      --output "$IVB_REPLAY_ROOT/results/$ivb_group-seed$ivb_seed" || break 2
  done
  python3 "$VAN3TWIN_PROJECT/work/ivb/analyze.py" \
    "$IVB_REPLAY_ROOT/$ivb_group" \
    > "$IVB_REPLAY_ROOT/results/$ivb_group-reception.md"
done
```

分析内存和 CSV 读取量较大，按上述串行执行。某对失败时先定位错误，不要通过删除检查、容忍重复或强行 `touch DONE` 来绕过。

### 7.3 每份输出怎么用

| 文件 | 阅读作用 |
|---|---|
| `summary.json` | 完整机器可读统计；含覆盖率、四格表、几何分组、路径审计、实际节点映射、物理派发审计 |
| `strict-metrics.csv` | 严格事件匹配下的干扰检测、10 dB SINR 判据和实际解码指标；不能误认为已采用消息匹配 |
| `结果.md` | 单对 B/C 的阅读版结果，含逻辑消息统计 |
| `blockage_links.csv` | 每条有向链路的 NLOSv 查询占比和观测区段数 |
| `blockage_intervals.csv` | 第一/最后一次 NLOSv 查询及相邻清晰查询边界；不是已知精确连续遮挡起止时间 |
| `blockage_summary.json` | 遮挡链路数量、观测区段、按明示规则筛选的频繁遮挡链路 |
| `*-reception.md` | A3/B/C 的 PRR、成功接收 SINR 和接收集合差异；原程序输出的 PRR 采用其 MetricSupervisor 定义 |

逻辑消息 DR 包含 MAC 接入时序变化；即使生成端报文相同，实际发送时间、完整 PSDU 和占用时长也可能不同。不得把其约 97% 的匹配覆盖率写成“严格同时间、相同完整帧的覆盖率”。

定义必须写清：`DR_all = 不一致数 / 全部匹配候选数`；`DR_union = 不一致数 / 至少一方判阳性的候选数`。分母为空输出 N/A；没有有效 RT 路径或被 120 dB 过滤掉的候选不能直接记为实际解码失败。

## 8. 手动绘图：必须让图使用新批次的分组结果

`plot_fixed.py` 的 `--results` 默认指向权威 `F/results`。**新复跑必须显式传 `--results`**，否则可能拿旧批次的频繁遮挡接收车辆集合筛选新数据。

### 8.1 完整 18 组完成后的两张图

宿主机执行（Matplotlib 使用容器内已验证环境）：

```bash
for ivb_group in native-d5 urban-nlosv-d5; do
  podman exec van3twin-ivb-b /home/sim/venvs/sionna101/bin/python \
    /workspace/ivb/ivb-fixed/plot_fixed.py \
    "$IVB_REPLAY_CONTAINER_ROOT/$ivb_group" \
    --seeds 1,2,3 \
    --results "$IVB_REPLAY_CONTAINER_ROOT/results" \
    --output "$IVB_REPLAY_CONTAINER_ROOT/results/$ivb_group-sinr.png" || break
done
```

同目录同时生成 PNG、SVG、JSON。PNG 用于 Markdown；SVG 用于进一步排版；JSON 记录每个配置、每个面板的实际样本数、非有限值剔除数、每个种子的筛选接收车辆及 2 dB 分箱宽度。

单种子 `one-native` 三配置都跑完后可把 `--seeds` 改成 `1`、分组改 `one-native`，对应分析目录仍须是 `results/one-native-seed1`。

### 8.2 图中六个面板的用途

| 面板 | 采样总体 | 要回答的问题与解释限制 |
|---|---|---|
| 左上：两技术成功接收 | 活跃车辆中，成功收到的 DSRC 与 NR 包合并 | 查看总体接收 SINR 分布。技术混合比例会改变曲线，不能单独归因于 NR |
| 右上：频繁遮挡接收车辆、两技术合并 | 每个种子在 C 中筛选出的接收车辆，对 A3/B/C 使用同一集合 | 查看该车辆群体的总体分布；若集合为空应显示无适用数据，不能解读为 0 SINR |
| 左中：成功 NR 接收 | 只含成功交给上层的 NR 包 | 去除 DSRC 混合影响；但仍有“只有成功包”的选择效应，不能据此推断全部发送质量 |
| 右中：频繁遮挡车辆的成功 NR 接收 | 同一车辆群体中的成功 NR 包 | 查看车辆遮挡群体的 NR 成功包质量，不等同于仅 NLOSv 时刻 |
| 左下：NR PSSCH 候选 | 接收 PHY 缓冲并在 SCI 过滤之前记录的 PSSCH，包含部分失败候选 | 观察成功包曲线遗漏的低 SINR 总体；不等于所有发出的 NR 包 |
| 右下：频繁遮挡车辆的 PSSCH 候选 | 上述接收车辆的候选 | 比较遮挡群体下更完整的接收候选 SINR；与右中结合判断成功筛选的影响 |

本轮权威结果中，`native-d5` 的三个种子均没有车辆满足默认频繁NLOSv接收车辆规则，因此右列三个面板为空是实际结果。`urban-nlosv-d5` 在10%规则下三个种子均只选中 **veh17**；它是NR接收车辆，因此右上“技术合并”面板与右中“仅NR”面板使用相同成功接收数据，曲线相同是总体相同所致。这一现象不能被描述成两次独立验证，也不能把单辆车推广为所有车辆遮挡情形。新批次要重新读取自己的 `summary.json/frequent_receivers`，不能假定仍是veh17。

横轴均为 SINR/dB，纵轴是概率密度 `1/dB`，曲线面积归一化而非包数。每条图例的 `n` 才是实际样本数。曲线是原始 2 dB 分箱直方图的阶梯线，没有拟合高斯；多峰、平滑程度本身不足以证明某个传播模型正确。`frequent_receivers` 按 C 的同技术入站查询定义：至少两段 NLOSv，且至少 10% 查询为 NLOSv；它涵盖入选车辆的全部时刻，不只遮挡瞬间。5%/10%/20% 的敏感性集合在 `summary.json` 中。

## 9. 新批次独立汇总为 Markdown：不触碰权威报告

现有 `finalize_fixed.py` 和 `plot_when_done.py` 固定使用 `F/runs`、`F/results`，还会更新项目根的权威结果及操作文档；`status.py` 也固定读取旧位置。**它们没有输出根参数，不能拿来直接汇总 `manual-reruns`。** 不要通过移动或软链接覆盖权威目录来适配它们。

目录中的seed1/2/3对应驱动参数`--seed`写入的ns-3 `--RngRun`运行编号；SUMO种子10和RT种子42固定。

以下命令只读新批次，调用 `finalize_fixed.aggregate` 的纯计算函数，不调用其 `main/summarize`，写到本次新目录。它核验 18 个 DONE、A3/B/C 条件、输入一致、物理派发、未解释候选，并输出三种子均值、覆盖率、恢复次数、链接和图。若某个条件不满足会停止。

```bash
python3 - "$IVB_FIXED" "$IVB_REPLAY_ROOT" <<'PY_REPORT'
from pathlib import Path
import json,statistics,sys
fixed,root=map(lambda x:Path(x).resolve(),sys.argv[1:])
sys.path.insert(0,str(fixed))
from finalize_fixed import aggregate
results=root/'results'
keys=('seed','sim_time','depth','binary_sha256','runtime_libraries_sha256',
      'patch_manifest','base_patch_manifest','scene_sha256','scene_assets_sha256',
      'sumo_inputs_sha256','configured_vehicles','diagnostic_scripts_sha256',
      'common_frequency_hz','position_threshold_m','project_configs_sha256')
lines=['# 手动复跑汇总','',f'批次目录：`{root}`。','',
       '本文为本次独立复跑结果；不替换历史权威报告。',
       '消息匹配包含实际发送时序变化；查询占比不是时间占比。','']
all_aggregates={};recoveries=[]
fmt=lambda x:'N/A' if x is None else f'{100*x:.2f}%'
for group in ('native-d5','urban-nlosv-d5'):
    pairs=[]
    lines += [f'## {group}','']
    for seed in (1,2,3):
        metas={}
        for case in ('A3','B','C'):
            d=root/group/f'{case}-seed{seed}'
            assert (d/'DONE').exists() and not (d/'FAILED').exists(),str(d)
            m=json.loads((d/'metadata.json').read_text());metas[case]=m
            assert m['exit_code']==0 and m['case']==case and m['seed']==seed
            assert m['sim_time']==50 and m['depth']==5
            assert m['common_frequency_hz']==5900000000
            assert len(m['configured_vehicles'])==20
            assert list(m['configured_vehicles'].values()).count('NR-V2X')==10
            assert list(m['configured_vehicles'].values()).count('DSRC')==10
            assert ('--interference=false' if case=='A3' else '--interference=true') in m['command']
            assert ('VAN3TWIN_LOS_ONLY' in m['settings'])==(case in ('A3','B'))
            r=d/'restarts.txt'
            recoveries.append({'group':group,'case':case,'seed':seed,
                               'restarts':len(r.read_text().splitlines()) if r.exists() else 0})
        for key in keys:
            assert metas['A3'][key]==metas['B'][key]==metas['C'][key],(group,seed,key)
        pairdir=results/f'{group}-seed{seed}'
        d=json.loads((pairdir/'summary.json').read_text())
        for audit in d['physical_dispatch_audit'].values():
            assert audit['receiver_population_from_inputs']
            assert audit['duplicate_injections']==0
            assert audit['max_copies_per_transmission_receiver']==1
        assert sum(v.get('no_outcome_record',0) for v in d['coverage']['actual_decoding'].values())==0
        cov=d['semantic_interference']['coverage']
        assert cov['application_hashes_collected']
        lines += [f"- seed{seed}：消息覆盖 B {fmt(cov['B_all_candidate_match_fraction'])}，C {fmt(cov['C_all_candidate_match_fraction'])}；匹配 {cov['matched']}；严格同时刻 {cov['exact_time']}。",
                  f"  [配对明细]({pairdir/'结果.md'})；[遮挡区段]({pairdir/'blockage_intervals.csv'})。"]
        pairs.append(d)
    agg=aggregate(pairs);all_aggregates[group]=agg
    lines += ['', '|指标|方向/信道|子集|匹配总数|DR_all种子均值|DR_union种子均值|',
              '|---|---|---|---:|---:|---:|']
    for a in agg:
        if a['subset'] in ('all','NLOSv','frequent_receivers'):
            lines.append(f"|{a['metric']}|{a['category']}|{a['subset']}|{a['matched_total']}|{fmt(a['seed_mean'])}|{fmt(a['union_seed_mean'])}|")
    png=results/f'{group}-sinr.png'
    assert png.exists() and png.with_suffix('.json').exists(),str(png)
    lines += ['',f'![三配置六面板SINR分布]({png})','',
              f'[接收层统计]({results/f"{group}-reception.md"})','']
lines += ['## 运行恢复','',
          f"18次运行中 {sum(r['restarts']>0 for r in recoveries)} 次存在恢复，合计 {sum(r['restarts'] for r in recoveries)} 次重启。",
          '恢复会清空缓存，不能据此声称逐比特一致或完全无中断。',
          '', '18次运行、六对B/C物理派发与候选解释检查通过。论文原地图、统计规则及PHY模型歧义仍须单独说明。']
(results/'manual-summary.json').write_text(json.dumps(all_aggregates,ensure_ascii=False,indent=2)+'\n')
(results/'manual-runtime-recovery.json').write_text(json.dumps(recoveries,ensure_ascii=False,indent=2)+'\n')
report=results/'手动复跑汇总.md'
report.write_text('\n'.join(lines)+'\n')
print(report)
PY_REPORT
```

这段汇总代码已用本轮18次保存数据在隔离临时目录执行验证，退出码为0，生成的68行聚合指标逐字段等于正式final-summary.json；临时输出已清理，原始数据未改。它没有另行启动新的18次仿真，其中核验项取自本轮最终汇总器。新批次仍应逐项检查图、完整四格表与恢复日志，不能只看脚本成功退出。

## 10. 原始文件、常见错误与定位顺序

### 10.1 每次运行的文件

| 文件 | 来源 / 意义 |
|---|---|
| `metadata.json` | 驱动记录实际命令、版本、种子、时间、源码/二进制/库/输入哈希、开始结束和退出码 |
| `DONE` / `FAILED` | 驱动完成标记 / 异常原因；不要手工创建 DONE |
| `HEARTBEAT` | 驱动约每 10 秒刷新，用于判断进程活性 |
| `ns3.log` | ns-3/SUMO 运行输出、最终 PRR、完成标记 |
| `rx.csv` | 成功收到的 CAM/CPM；不是全部发送或全部失败候选 |
| `prr_11p.csv` / `prr_nrv2x.csv` | 每车 PRR 与时延等原程序统计 |
| `nodes.csv` / `vehicle_exits.csv` | 实际车辆与节点/RNTI 绑定、入场和退出，用于活跃候选与标签校正 |
| `dispatch.csv` | 每次物理发送标识、时间、时长及消息尝试信息 |
| `generated_messages.csv` | 应用消息生成标识、应用字节指纹、大小 |
| `interference.csv` | 每次跨技术干扰候选、是否通过模型门限及关联物理发送 |
| `phy_candidates.csv` | NR 在 SCI 过滤前的 PSCCH/PSSCH 候选与 SINR，包含未成功接收候选 |
| `phy_decisions.csv` / `phy_skips.csv` | 实际解码判断、跳过原因；用于解释 SCI 失败、HARQ 已解码等路径 |
| `sionna_geometry.csv` / `geometry_snapshots.jsonl` | 查询时实际网格遮挡分类与几何状态；类别 LOS、NLOS-static、NLOSv |
| `pathloss_audit.csv` | 有效射线路径数量、损耗与无路径占位审计 |
| `paper_parameters.csv` | 程序实际频率、带宽、MCS、发送次数等参数；`common,sensitivity_dbm` 的记录名称不证明 NR 使用同一灵敏度门限 |
| `proxy.log` / `server-N.log` | 代理状态 / 第 N 次 RT 服务输出 |
| `restarts.txt` | 每次恢复的时间、原因和待处理请求；不存在通常表示没有重启 |

### 10.2 常见错误

| 现象 | 优先检查 | 处理原则 |
|---|---|---|
| `flock` / `Resource temporarily unavailable` | 容器内是否已有 `run_diagnostics`、ns-3 或 SUMO | 等当前任务结束或换空闲容器；不要删除锁来绕过活动进程 |
| `Address already in use` | 8103/8104/3400 的占用进程 | 先识别归属；只停止自己那次实验的进程，避免全局 `pkill python` |
| `Refusing to overwrite existing run` | 输出目录是否已有不完整日志或旧 DONE | 换新目录保留失败证据；不是删除失败结果后强行续跑 |
| `Proxy did not become ready` | `proxy.log`、Python 环境、端口 | 检查驱动期待的解释器、依赖和代理退出原因 |
| `no setup` / Mitsuba 加载失败 | 第一个 `server-N.log`、scene.xml 引用、网格路径 | 核对输入资产和环境；切勿靠改成空场景“跑通” |
| RT 长时间无响应 | 服务 CPU、最新请求、`restarts.txt` | 默认单请求 300 秒超时、启动最多 600 秒，代理有恢复机制；长跑仍受单次总限时约束 |
| 退出码 137 | 主机内存、容器限制、内核 OOM 记录 | 降低并行度，保留日志；不要把被杀实验标为完成 |
| 短跑 PRR 为 0 | 仿真是否仅 6—8 秒 | 短跑只验流程；正式 PRR 用 50 秒结果 |
| 不兼容元数据 | B/C 脚本、库、输入、depth、seed 是否一致 | 按不同批次独立保存，不能跳过一致性检查 |
| 物理派发标签不一致 | 使用了哪个版本 `analyze_diagnostics.py`，`nodes.csv` 是否完整 | 本轮分析已按实际节点映射修正早期槽位标签；旧分析器会在该处失败 |
| `Repeated cross-RAT injection` | C++ 是否已正确应用最终补丁并重新编译 | 这是物理模型错误，必须修复重跑，不能统计去重 |
| 无法导入 NumPy/Matplotlib | 是否误用宿主机或容器系统 Python 绘图 | 用 `/home/sim/venvs/sionna101/bin/python` |
| 遮挡子集为空 | 原场景实际没有 NLOSv，或筛选阈值无车辆入选 | 输出 N/A/无适用数据；不要伪造非空曲线 |
| 末尾有 SUMO peer shutdown 文本 | ns-3 退出码、`Simulation time:`、DONE | 综合判断；某条关闭日志本身不是失败或成功的充分条件 |

定位日志的例子（宿主机）：

```bash
cat "$IVB_REPLAY_ROOT/native-d5/C-seed1/FAILED"
tail -n 60 "$IVB_REPLAY_ROOT/native-d5/C-seed1/ns3.log"
tail -n 60 "$IVB_REPLAY_ROOT/native-d5/C-seed1/proxy.log"
rg -n 'Assertion|Traceback|ERROR|giving up|Aborted' "$IVB_REPLAY_ROOT/native-d5/C-seed1"/server-*.log
```

第一条只在存在 FAILED 时执行。没有错误输出不等于模拟已完成；还应核对 DONE、metadata 与全部候选解释。

## 11. 改代码与重新编译：有前置顺序

当前三个容器已经是最终版本。**单纯手动复跑无需再次打补丁或编译。** 以下供改代码或恢复旧树时使用，执行前必须确认对应容器空闲。

### 11.1 本轮最终补丁的真实前置

本轮 `patch_fixed.py` 的输入是“已经完成早期配置和上一轮诊断补丁”的已知树，不是刚 clone 的 VaN3Twin。修改顺序概念如下：

```text
上游 VaN3Twin/ns-3/NR 初始化及传播/SignalInfo适配
 → coexistence 示例日志/开关补丁
 → LOS-only 模式补丁
 → 开启上游 interference 源文件替换
 → --altitude 补丁
 → dr/patch_diagnostics.py（记录干扰、PHY、节点、几何查询时间）
 → ivb-fixed/patch_fixed.py（修复物理派发、消息标签、频率和发送次数）
 → CMake编译
```

实际历史树还包含早期构建兼容和关闭逻辑修正。`patch_fixed.py` 会使用本轮备份和历史已知哈希拒绝未知改动；`--restore` 只恢复到本轮修复之前的诊断版本。不要把它称为上游完整恢复或通用“一键补丁”。

若已确认当前树就是上一轮已验证诊断树，可运行：

```bash
podman exec van3twin-ivb python3 /workspace/ivb/ivb-fixed/patch_fixed.py /home/sim/VaN3Twin/ns-3-dev
podman exec --workdir /home/sim/VaN3Twin/ns-3-dev van3twin-ivb \
  cmake --build cmake-cache --target v2v-coexistence-80211p-nrv2x -j 3
```

三个容器是三份源码，改一个不自动改另外两个。若要保持正式对照一致，全部空闲后逐个应用和编译，再检查二进制和运行库哈希。不要在正式运行一半时改共享 Python 脚本或场景。

恢复命令仅供回退测试；回退后需要重新编译，而且不能再把该程序与最终修正版结果混用：

```bash
podman exec van3twin-ivb python3 /workspace/ivb/ivb-fixed/patch_fixed.py /home/sim/VaN3Twin/ns-3-dev --restore
```

### 11.2 为什么不要再次随意开关 interference

上游 `switch_ms-van3t-interference.sh on/off` 会复制整份 Wi-Fi、Spectrum、TxTracker 相关文件。对最终修复树再执行，可能覆盖已经修复的物理派发入口。因此日常选择 A3/B/C 应使用驱动的 `--interference` 运行参数，不要为了运行 A3 把源码切到 `off`。

## 12. 本轮自定义源码：逐文件用途

此表覆盖 `ivb-fixed` 顶层全部实际 Python 源码、诊断头文件和补丁/清单；“保留工具”与“正式使用”明确区分。不是把每个脚本都运行一次：有些会固定写权威结果，通常只阅读。

| 源码 / 文件 | 作用、调用和运行位置 |
|---|---|
| [run_diagnostics.py](./work/ivb/ivb-fixed/run_diagnostics.py) | 容器内单次入口；参数化输出目录；持有排他锁；设置环境、二进制/输入哈希；启动 RT 代理和 ns-3；检查完成与清理自己进程 |
| [run_matrix.py](./work/ivb/ivb-fixed/run_matrix.py) | 正式批次调度器；一容器一配置、顺序两场景三种子；输出目录硬编码，历史结果复跑会被重用 |
| [sionna_proxy.py](./work/ivb/ivb-fixed/sionna_proxy.py) | CPU RT 代理与进程恢复；8103→8104；维护最近车辆位置、重试和重启日志 |
| [sionna_server.py](./work/ivb/ivb-fixed/sionna_server.py) | 本轮薄封装；加载上一级 CPU launcher，加入统一 5.9 GHz、逐车天线偏移、SUMO车头→车身中心平移，并安装几何观测 |
| [geometry.py](./work/ivb/ivb-fixed/geometry.py) | 使用实际 Mitsuba 三角网格相交区分静态/车辆遮挡；排除链路两端自身车身；记录位置快照、查询分类、有效路径及占位损耗；去除重复日志不改变 RT 调用 |
| [ivb-diagnostics.h](./work/ivb/ivb-fixed/ivb-diagnostics.h) | C++ 观测共用代码：CSV文件、消息 PacketTag、AirTag、字节指纹、物理 TxScope、发送尝试序号、逐车天线高度；PacketTag 不写进无线负载，不调用随机数 |
| [patch_fixed.py](./work/ivb/ivb-fixed/patch_fixed.py) | 把已知诊断树改成最终模型；校验全部文件再修改，备份/导出/生成diff，支持回退；不会编译 |
| [fixed.patch](./work/ivb/ivb-fixed/fixed.patch) | 相对前置诊断树的文本差异；不是从上游原始仓库开始的全部修改 |
| [patch-manifest.json](./work/ivb/ivb-fixed/patch-manifest.json) | 最后7个目标的前后 SHA-256；分析和审计用 |
| [base-patch-manifest.json](./work/ivb/ivb-fixed/base-patch-manifest.json) | 前置诊断补丁清单副本，作为正式运行身份的一部分 |
| [analyze_diagnostics.py](./work/ivb/ivb-fixed/analyze_diagnostics.py) | 分析基础：Run、实际节点映射、活跃时间、严格配对、四格表/两种DR、实际解码路径、几何和频繁遮挡接收群体 |
| [analyze_fixed.py](./work/ivb/ivb-fixed/analyze_fixed.py) | 主分析；调用上述基础，增加独立接收机总体与零重复审计、生成端消息配对、应用字节/完整PSDU分别校验、时序偏移和CAM/CPM覆盖 |
| [summarize_blockage.py](./work/ivb/ivb-fixed/summarize_blockage.py) | 导出NLOSv观测区段、每链路查询占比和频繁链路；不插值伪造精确持续时间 |
| [plot_fixed.py](./work/ivb/ivb-fixed/plot_fixed.py) | 正式六面板主图；读 A3/B/C 日志和 C 选出的每种子车辆群体；支持 `--results`，输出PNG/SVG/样本数JSON |
| [plot_diagnostics.py](./work/ivb/ivb-fixed/plot_diagnostics.py) | 保留的单对诊断散点/差分图工具；读取配对事件。不是最终两张六面板主图的生成器 |
| [finalize_fixed.py](./work/ivb/ivb-fixed/finalize_fixed.py) | 原权威批次自动分析、跨配置元数据核验、汇总与文档更新；可用 `--watch` 等待，目录硬编码 |
| [plot_when_done.py](./work/ivb/ivb-fixed/plot_when_done.py) | 容器内等待18次DONE和6份ANALYZED后调用plot_fixed，写PLOTS_DONE；仅原权威批次 |
| [status.py](./work/ivb/ivb-fixed/status.py) | 宿主机查询原权威批次DONE、最近几何查询仿真时刻、墙钟时间和汇总进度；不支持新输出根 |
| [make_urban_nlosv.py](./work/ivb/ivb-fixed/make_urban_nlosv.py) | 从封存原SUMO/RT输入创建20车混合车型变体；固定高车身ID、生成金属盒网格、混凝土材料与逐车天线/尺寸配置；拒绝覆盖输出 |
| [validate_urban_geometry.py](./work/ivb/ivb-fixed/validate_urban_geometry.py) | 读取旧轮保存交通状态，对新混合车流几何做离线落地、材料与遮挡验证；使用硬编码输入/输出，不是新无线性能实验 |
| [check_observation.py](./work/ivb/ivb-fixed/check_observation.py) | 调用驱动跑6秒观测开/关A2或C并比较rx、两份PRR CSV字节哈希；目录硬编码，已有结果通常重用 |
| [test_fixed.py](./work/ivb/ivb-fixed/test_fixed.py) | 单元测试：物理重复/缺接收机拒绝、逻辑消息歧义/时序偏移/内容不等、活跃边界、车辆群体、实际节点映射等 |
| [test_base_analysis.py](./work/ivb/ivb-fixed/test_base_analysis.py) | 基础测试：DR分母与空总体、匹配覆盖、候选重复、解码记录和几何统计边界 |
| [backup](./work/ivb/ivb-fixed/backup) / [manifests](./work/ivb/ivb-fixed/manifests) | 补丁回退基准与已验证版本哈希历史；不是另一批待分析结果 |

前置源码与早期工具：

| 文件 | 在完整复现中的作用 |
|---|---|
| [work/ivb/patch_coexistence_example.py](./work/ivb/patch_coexistence_example.py) | 给原共存示例增加运行时共存开关、rx-log与PRR输出路径、成功CAM/CPM记录 |
| [work/ivb/patch_los_only.py](./work/ivb/patch_los_only.py) | 改实际编译的传播功率/时延/频域衰落等文件，增加`VAN3TWIN_LOS_ONLY`，供A3/B使用 |
| [work/custom-scene/patch_altitude.py](./work/custom-scene/patch_altitude.py) | 增加示例`--altitude`并传给TraCI节点，前置高度修复 |
| [work/ivb/dr/patch_diagnostics.py](./work/ivb/dr/patch_diagnostics.py) | 前置观测补丁；修改TxTracker、NR PHY、示例、TraCI、RT连接及头文件，加入干扰/PHY/绑定/查询时间记录 |
| [work/ivb/sionna_server.py](./work/ivb/sionna_server.py) | 本轮仍动态加载的CPU launcher：设置Mitsuba后端、线程、整数采样；修正LOS判断与车身/天线高度；禁用未使用且会出错的速度赋值 |
| [work/ivb/analyze.py](./work/ivb/analyze.py) | 仍用于正式接收层统计：解析MetricSupervisor PRR、成功包SINR、相同seed下接收集合DR |
| [work/ivb/run_one.sh](./work/ivb/run_one.sh) / [run_case.sh](./work/ivb/run_case.sh) | 早期单组流程；当前最终复跑用新run_diagnostics，不使用这里手工标记DONE的方法 |
| [work/ivb/run_matrix_fixed.sh](./work/ivb/run_matrix_fixed.sh) / [run_a3.sh](./work/ivb/run_a3.sh) | 历史矩阵调度；以3次交互为主，不能替代本轮18组 |
| [work/ivb/plot_sinr.py](./work/ivb/plot_sinr.py) / [plot_sinr_pooled.py](./work/ivb/plot_sinr_pooled.py) | 早期分技术/合并成功接收SINR图；不含本轮完整PSSCH候选总体 |
| [work/ivb/render_scene.py](./work/ivb/render_scene.py) | 静态场景预览，帮助核对车辆与道路几何，不输出通信性能 |
| [work/ivb/dr/build_wide_capture.py](./work/ivb/dr/build_wide_capture.py) | 旧轮临时拓宽NR传播捕获上限以诊断缺失候选；本轮正式数据保留120dB，未用wide-capture二进制 |
| [work/ivb/dr/record_lifecycle.py](./work/ivb/dr/record_lifecycle.py) | 旧轮独立记录SUMO入场/退出以分析活跃候选；本轮由运行内nodes/exits记录替代 |
| [work/ivb/dr/make_blockage_scene.py](./work/ivb/dr/make_blockage_scene.py) | 旧6车遮挡与墙体诊断场景构造；与本轮20车城市变体分开 |
| [work/ivb/dr/test_geometry.py](./work/ivb/dr/test_geometry.py) | 旧轮几何分类验证；不重算正式性能结果 |

旧轮 `dr` 下的 run_batch/run_blockage_matrix/run_wall_matrix/run_third_seed/run_wide_matrix、analyze_diagnostics、plot_diagnostics、finalize_results、status 等分别是旧批次调度/分析/汇总。它们保留作问题追溯；重跑本轮时使用 `ivb-fixed` 版本，不能将旧统计与修复后数据混合。

## 13. C++ 核心源码：在哪里改，为什么影响结果

表内链接优先指向最终补丁导出，其他指向从实际容器导出的只读参考。所有相对 `src/…` 路径均相对于容器实际编译树 `/home/sim/VaN3Twin/ns-3-dev`。导出文件只供阅读；修改导出文件不会自动触发容器重编译。

### 13.1 本轮最终修改的7个文件

| 文件 | 原有职责与本轮修改 |
|---|---|
| [v2v-coexistence-80211p-nrv2x.cc](./work/ivb/ivb-fixed/patched-source/src/automotive/examples/v2v-coexistence-80211p-nrv2x.cc) | 主实验入口：解析参数、创建20节点/无线设备、配置NR资源与Wi-Fi、设置TraCI启动/退出回调、安装CAM/CPM、记录RX/PRR和PHY trace。最终统一5.9GHz、检查10MHz Wi-Fi、PSSCH最大发送3、记录实际参数和退出 |
| [yans-wifi-channel.cc](./work/ivb/ivb-fixed/patched-source/src/wifi/model/yans-wifi-channel.cc) | Wi-Fi物理发送向同技术接收机传播的入口。把跨技术AddInterferenceFrom11p移出接收机循环，每个PPDU只调用一次；记录消息身份/完整PSDU指纹/物理发送上下文 |
| [multi-model-spectrum-channel.cc](./work/ivb/ivb-fixed/patched-source/src/spectrum/model/multi-model-spectrum-channel.cc) | NR频谱信号传播和过滤入口。把跨技术AddInterferenceFromCV2X移到接收机循环、转换与MaxLoss过滤之前，每个信号只派发一次 |
| [txTracker.cc](./work/ivb/ivb-fixed/patched-source/src/automotive/model/TxTracker/txTracker.cc) | 登记两种技术设备，遍历异技术接收机、计算跨技术干扰及门限、注入其PHY。本轮只接受已登记NR发送设备，关联物理发送；前置补丁记录干扰候选 |
| [caBasicService.cc](./work/ivb/ivb-fixed/patched-source/src/automotive/model/Facilities/caBasicService.cc) | 按CAM规则生成并编码车辆自身状态消息；本轮在应用字节生成后附加站ID/类型1/生成纳秒PacketTag并记应用指纹 |
| [cpBasicService.cc](./work/ivb/ivb-fixed/patched-source/src/automotive/model/Facilities/cpBasicService.cc) | 生成CPM协同感知消息；附加同类观测标签，类型2，与CAM分别统计覆盖 |
| [ivb-diagnostics.h](./work/ivb/ivb-fixed/patched-source/src/automotive/model/TxTracker/ivb-diagnostics.h) | 物理发送上下文、消息/PHY观测Tag、CSV、指纹、天线覆盖配置的共同实现；来自共享脚本目录头文件，经patch_fixed复制进编译树 |

重复注入的根因是“外层同技术RX循环 × 内层异技术RX循环”。最终改为“每个物理发送一次 × 异技术RX循环”。2车/4车边界测试同时验证无同技术接收机时仍能跨技术派发，以及增加同技术接收机不会倍增跨技术干扰。

### 13.2 核心上游及前置修改文件

已从主容器导出55个核心文件，7 个最终修改源见上一表，其余 48 个逐一如下。每个文件的模块、SHA-256、大小及关键补丁哈希核验见[源码参考清单](./work/ivb/ivb-fixed/source-reference/manifest.json)。清单中 `matches_formal_patch_manifest=true` 表示该文件与正式运行补丁清单一致，`null` 表示它不属于这些补丁的校验目标，不能解释成失败。

| 实际树内文件 | 作用 / 在链路中的位置 |
|---|---|
| [src/automotive/model/TxTracker/txTracker.h](./work/ivb/ivb-fixed/source-reference/ns-3-dev/src/automotive/model/TxTracker/txTracker.h) | 共存设备表、技术类型、跨技术干扰接口与门限成员定义；实现见最终txTracker.cc。 |
| [src/automotive/model/Facilities/caBasicService.h](./work/ivb/ivb-fixed/source-reference/ns-3-dev/src/automotive/model/Facilities/caBasicService.h) | CAM服务接口、生成触发参数、车辆数据提供者和发送/接收回调声明；实现见最终caBasicService.cc。 |
| [src/automotive/model/Facilities/cpBasicService.h](./work/ivb/ivb-fixed/source-reference/ns-3-dev/src/automotive/model/Facilities/cpBasicService.h) | CPM服务接口、感知数据和发送/接收回调声明；实现见最终cpBasicService.cc。 |
| [src/automotive/model/Facilities/BSContainer.cc](./work/ivb/ivb-fixed/source-reference/ns-3-dev/src/automotive/model/Facilities/BSContainer.cc) | 组装每车CAM/CPM、传输Socket、TraCI车辆数据提供者与MetricSupervisor，设置服务并在退出时清理。 |
| [src/automotive/model/Facilities/BSContainer.h](./work/ivb/ivb-fixed/source-reference/ns-3-dev/src/automotive/model/Facilities/BSContainer.h) | 基本服务容器的接口与服务实例成员；setupContainer选择启用哪些消息，linkMetricSupervisor连接统计。 |
| [src/automotive/model/Facilities/vdpTraci.cc](./work/ivb/ivb-fixed/source-reference/ns-3-dev/src/automotive/model/Facilities/vdpTraci.cc) | 把TraCI查询到的位置、速度、加速度、朝向等转换成CAM/CPM所需车辆数据。 |
| [src/automotive/model/Facilities/vdpTraci.h](./work/ivb/ivb-fixed/source-reference/ns-3-dev/src/automotive/model/Facilities/vdpTraci.h) | 基于TraCI的车辆数据提供者类声明，连接TraciClient和通用VDP接口。 |
| [src/automotive/model/Facilities/vdp.h](./work/ivb/ivb-fixed/source-reference/ns-3-dev/src/automotive/model/Facilities/vdp.h) | 车辆数据提供者抽象接口、数据类型和不可用值约定，隔离消息服务与交通来源。 |
| [src/automotive/model/Measurements/MetricSupervisor.cc](./work/ivb/ivb-fixed/source-reference/ns-3-dev/src/automotive/model/Measurements/MetricSupervisor.cc) | 原项目PRR、时延、按车辆/距离范围统计。示例基线距离默认150m，不能等同于自行定义的全网络收到/发出比例。 |
| [src/automotive/model/Measurements/MetricSupervisor.h](./work/ivb/ivb-fixed/source-reference/ns-3-dev/src/automotive/model/Measurements/MetricSupervisor.h) | 统计接口、PRR/时延状态、车辆过滤和查询定义；解释分母时同时阅读实现。 |
| [src/nr/model/nr-spectrum-phy.cc](./work/ivb/ivb-fixed/source-reference/ns-3-dev/src/nr/model/nr-spectrum-phy.cc) | NR sidelink的PSCCH/PSSCH发射接收、SINR、错误模型/SCI/HARQ流程。前置补丁给burst加AirTag，在SCI过滤前记候选，并记录跳过原因。 |
| [src/nr/model/nr-spectrum-phy.h](./work/ivb/ivb-fixed/source-reference/ns-3-dev/src/nr/model/nr-spectrum-phy.h) | NR PHY接收信号状态、PSCCH/PSSCH方法与trace声明；共存干扰和候选观测在此类连接。 |
| [src/nr/model/nr-interference.cc](./work/ivb/ivb-fixed/source-reference/ns-3-dev/src/nr/model/nr-interference.cc) | 通用NR干扰累积与chunk处理实现；需与sidelink专用NrSlInterference区分。 |
| [src/nr/model/nr-interference.h](./work/ivb/ivb-fixed/source-reference/ns-3-dev/src/nr/model/nr-interference.h) | 通用NR干扰模型接口、噪声/信号和chunk处理器声明。 |
| [src/nr/model/nr-sl-interference.cc](./work/ivb/ivb-fixed/source-reference/ns-3-dev/src/nr/model/nr-sl-interference.cc) | sidelink专用功率谱、信号叠加、干扰与SINR分段计算，参与NR sidelink实际接收判断。 |
| [src/nr/model/nr-sl-interference.h](./work/ivb/ivb-fixed/source-reference/ns-3-dev/src/nr/model/nr-sl-interference.h) | sidelink干扰类的AddSignal/StartRx/EndRx、噪声和SINR/功率处理接口；外来DSRC干扰通过该接收链路生效。 |
| [src/traci/model/traci-client.cc](./work/ivb/ivb-fixed/source-reference/ns-3-dev/src/traci/model/traci-client.cc) | 启动SUMO、周期同步、车辆入场/退出、位置到MobilityModel。前置诊断记录实际绑定/高度，供活跃窗口和标签映射。 |
| [src/traci/model/traci-client.h](./work/ivb/ivb-fixed/source-reference/ns-3-dev/src/traci/model/traci-client.h) | TraCI客户端属性、车辆与节点映射、入场退出回调声明；示例设置的SumoPort/Altitude等在此关联。 |
| [src/traci/model/sumo-TraCIAPI.cc](./work/ivb/ivb-fixed/source-reference/ns-3-dev/src/traci/model/sumo-TraCIAPI.cc) | TraCI命令层实现：车辆属性查询、simulationStep及连接关闭；用户无需手工拼二进制。 |
| [src/traci/model/sumo-TraCIAPI.h](./work/ivb/ivb-fixed/source-reference/ns-3-dev/src/traci/model/sumo-TraCIAPI.h) | TraCIAPI及vehicle/simulation等作用域公开接口，定义C++调用形式。 |
| [src/traci/model/sumo-socket.cc](./work/ivb/ivb-fixed/source-reference/ns-3-dev/src/traci/model/sumo-socket.cc) | TCP连接、接收完整消息与发送字节实现；SUMO未启动/端口错误应从这里的网络错误向上定位。 |
| [src/traci/model/sumo-socket.h](./work/ivb/ivb-fixed/source-reference/ns-3-dev/src/traci/model/sumo-socket.h) | Socket封装类、连接状态、收发和关闭接口声明。 |
| [src/traci/model/sumo-storage.cc](./work/ivb/ivb-fixed/source-reference/ns-3-dev/src/traci/model/sumo-storage.cc) | 把整数、浮点、字符串和列表读写成TraCI二进制字段，处理长度与字节序。 |
| [src/traci/model/sumo-storage.h](./work/ivb/ivb-fixed/source-reference/ns-3-dev/src/traci/model/sumo-storage.h) | 二进制缓冲区和类型化read/write接口声明，是TraCIAPI与Socket之间的编码层。 |
| [src/traci/model/sumo-TraCIConstants.h](./work/ivb/ivb-fixed/source-reference/ns-3-dev/src/traci/model/sumo-TraCIConstants.h) | TraCI命令、变量、响应和类型编号；它是协议常量，不是需要手动设定的无线参数。 |
| [src/traci/model/sumo-TraCIDefs.h](./work/ivb/ivb-fixed/source-reference/ns-3-dev/src/traci/model/sumo-TraCIDefs.h) | TraCI位置、颜色、阶段等数据结构及类型定义，配合协议常量和Storage编解码。 |
| [src/sionna/sionna_v1_server_script.py](./work/ivb/ivb-fixed/source-reference/ns-3-dev/src/sionna/sionna_v1_server_script.py) | 真正的上游RT服务：解析UDP、加载scene、更新车体/天线、PathSolver求解、缓存并返回增益/时延/LOS。本轮wrapper在内存修正后执行。 |
| [src/sionna/model/sionna-connection-handler.cc](./work/ivb/ivb-fixed/source-reference/ns-3-dev/src/sionna/model/sionna-connection-handler.cc) | 车辆ID/位置到UDP位置更新和路径增益/时延/LOS查询、连接关闭及结果处理；前置诊断增加查询的仿真纳秒时刻。 |
| [src/sionna/model/sionna-connection-handler.h](./work/ivb/ivb-fixed/source-reference/ns-3-dev/src/sionna/model/sionna-connection-handler.h) | RT连接处理器的公开位置/查询接口，供传播模型与移动模块调用。 |
| [src/sionna/helper/sionna-helper.cc](./work/ivb/ivb-fixed/source-reference/ns-3-dev/src/sionna/helper/sionna-helper.cc) | 当前只是包含头文件的空实现单元；实际Sionna配置方法以内联形式放在配套.h，不能误认为此文件负责启动Python服务。 |
| [src/sionna/helper/sionna-helper.h](./work/ivb/ivb-fixed/source-reference/ns-3-dev/src/sionna/helper/sionna-helper.h) | SionnaHelper单例，保存是否使用RT并设置服务IP、本机模式和verbose等共享配置。 |
| [src/propagation/model/propagation-loss-model.cc](./work/ivb/ivb-fixed/source-reference/ns-3-dev/src/propagation/model/propagation-loss-model.cc) | 功率/路径损耗公共入口；完整RT使用Sionna功率，VAN3TWIN_LOS_ONLY时保留解析功率。 |
| [src/propagation/model/propagation-loss-model.h](./work/ivb/ivb-fixed/source-reference/ns-3-dev/src/propagation/model/propagation-loss-model.h) | 传播损耗基类和模型接口，定义CalcRxPower等调用和模型链接。 |
| [src/propagation/model/propagation-delay-model.cc](./work/ivb/ivb-fixed/source-reference/ns-3-dev/src/propagation/model/propagation-delay-model.cc) | 传播时延公共入口；完整RT采用Sionna时延，LOS-only保留解析时延。 |
| [src/propagation/model/propagation-delay-model.h](./work/ivb/ivb-fixed/source-reference/ns-3-dev/src/propagation/model/propagation-delay-model.h) | 传播时延类接口及计算方法声明。 |
| [src/propagation/model/three-gpp-propagation-loss-model.cc](./work/ivb/ivb-fixed/source-reference/ns-3-dev/src/propagation/model/three-gpp-propagation-loss-model.cc) | 3GPP通用大尺度损耗计算、信道条件和参数模型实现，与V2V子类及NrHelper配合。 |
| [src/propagation/model/three-gpp-propagation-loss-model.h](./work/ivb/ivb-fixed/source-reference/ns-3-dev/src/propagation/model/three-gpp-propagation-loss-model.h) | 3GPP传播基类、参数和派生模型接口，定义共享属性和计算结构。 |
| [src/propagation/model/three-gpp-v2v-propagation-loss-model.cc](./work/ivb/ivb-fixed/source-reference/ns-3-dev/src/propagation/model/three-gpp-v2v-propagation-loss-model.cc) | Highway/Urban的V2V损耗分支；当前NR实际选择Highway，不因画面是城市就自动变成Urban。 |
| [src/propagation/model/three-gpp-v2v-propagation-loss-model.h](./work/ivb/ivb-fixed/source-reference/ns-3-dev/src/propagation/model/three-gpp-v2v-propagation-loss-model.h) | V2V Highway与Urban传播类声明及其LOS/NLOS计算接口。 |
| [src/spectrum/model/three-gpp-spectrum-propagation-loss-model.cc](./work/ivb/ivb-fixed/source-reference/ns-3-dev/src/spectrum/model/three-gpp-spectrum-propagation-loss-model.cc) | 3GPP频域/小尺度传播入口；LOS-only保留解析计算，完整RT分支与Sionna共用配置关联。 |
| [src/nr/helper/nr-helper.cc](./work/ivb/ivb-fixed/source-reference/ns-3-dev/src/nr/helper/nr-helper.cc) | 创建并连接NR设备、信道和传播模型；V2V_Highway实际映射到ThreeGppV2vHighway传播及信道条件模型。 |
| [src/propagation/model/channel-condition-model.cc](./work/ivb/ivb-fixed/source-reference/ns-3-dev/src/propagation/model/channel-condition-model.cc) | LOS/NLOS信道条件对象和解析模型；理解随机LOS基线A与RT注入A3的区别时阅读。 |
| [src/propagation/model/cni-urbanmicrocell-propagation-loss-model.cc](./work/ivb/ivb-fixed/source-reference/ns-3-dev/src/propagation/model/cni-urbanmicrocell-propagation-loss-model.cc) | DSRC解析城市微蜂窝损耗；LOS-only使用RT的LOS状态选择解析分支。真正编译此处，不是automotive/propagation-extended模板。 |
| [src/wifi/model/interference-helper.cc](./work/ivb/ivb-fixed/source-reference/ns-3-dev/src/wifi/model/interference-helper.cc) | 累积Wi-Fi端信号与干扰事件，计算分段SINR及错误概率相关量。 |
| [src/wifi/model/wifi-phy.cc](./work/ivb/ivb-fixed/source-reference/ns-3-dev/src/wifi/model/wifi-phy.cc) | Wi-Fi通用发射/接收状态机、频率/带宽、灵敏度和解码流程；运行时频率断言读取其属性。 |
| [src/wifi/model/yans-wifi-phy.cc](./work/ivb/ivb-fixed/source-reference/ns-3-dev/src/wifi/model/yans-wifi-phy.cc) | Yans Wi-Fi PHY与信道连接及接收信号入口，承接跨技术外来干扰。 |
| [src/automotive/model/BTP/btp.cc](./work/ivb/ivb-fixed/source-reference/ns-3-dev/src/automotive/model/BTP/btp.cc) | ITS BTP端口分发与上下层连接，CAM/CPM经它交给GeoNetworking，接收时按端口还原服务。 |
| [src/automotive/model/GeoNet/geonet.cc](./work/ivb/ivb-fixed/source-reference/ns-3-dev/src/automotive/model/GeoNet/geonet.cc) | GeoNetworking报头、地址及发送/接收和转发流程，连接BTP和底层广播Socket。 |

ASN.1 编解码目录包含大量生成的 `.c/.h`，ns-3 的 core/network/mobility/wave、NR MAC/调度/错误模型、Mitsuba/Dr.Jit库也有大量间接依赖。以上逐文件说明覆盖本轮自定义文件与55份核心参考源，不把整个依赖栈误称为55个源文件。需要追踪其他符号时，以容器完整编译树、CMake源列表和依赖头文件继续定位；已加载运行库的版本及SHA-256见每次metadata。
## 14. 场景与配置文件：每类输入的作用

| 文件 / 目录 | 作用 |
|---|---|
| [original-sumo](./work/ivb/ivb-fixed/scene-inputs/original-sumo) | 构造混合车流所用原SUMO输入快照；native正式运行仍读取容器示例目录 |
| [original-sionna](./work/ivb/ivb-fixed/scene-inputs/original-sionna) | 原静态/车辆RT资产快照，供变体构造，不等同于每次查询的动态位置 |
| [urban-nlosv/sumo/map.sumo.cfg](./work/ivb/ivb-fixed/scene-inputs/urban-nlosv/sumo/map.sumo.cfg) | SUMO总配置，引用路网、路由及其他输入；驱动通过临时工作目录链接到这一套文件 |
| [urban-nlosv/sumo/map.net.xml](./work/ivb/ivb-fixed/scene-inputs/urban-nlosv/sumo/map.net.xml) | 实际道路、车道、连接、坐标投影和交通设施；PRR经纬度距离也依赖投影 |
| [urban-nlosv/sumo/cars.rou.xml](./work/ivb/ivb-fixed/scene-inputs/urban-nlosv/sumo/cars.rou.xml) | 显式veh1…veh20、车型尺寸、发车时间、路线；它影响交通和技术分配 |
| [urban-nlosv/sumo/rerouter.add.xml](./work/ivb/ivb-fixed/scene-inputs/urban-nlosv/sumo/rerouter.add.xml) | 路由重分配/延续等SUMO附加逻辑；实际是否引用以cfg为准 |
| [urban-nlosv/sionna/scene.xml](./work/ivb/ivb-fixed/scene-inputs/urban-nlosv/sionna/scene.xml) | Mitsuba/Sionna场景索引：网格路径、对象ID、材料和变换 |
| [urban-nlosv/sionna/meshes](./work/ivb/ivb-fixed/scene-inputs/urban-nlosv/sionna/meshes) | `.ply`真实三角面几何；Ground/建筑决定静态反射和遮挡，car_1…car_20决定动态车体遮挡 |
| [urban-nlosv/antennas.json](./work/ivb/ivb-fixed/scene-inputs/urban-nlosv/antennas.json) | 仅列高车身车辆的实际天线高度与相对车身中心偏移；其他车辆沿用1.8/1.05m |
| [urban-nlosv/vehicle_geometry.json](./work/ivb/ivb-fixed/scene-inputs/urban-nlosv/vehicle_geometry.json) | 每车长宽高、天线高及SUMO车头锚点说明；server依据车长移动body |
| [urban-nlosv/simulation.json](./work/ivb/ivb-fixed/scene-inputs/urban-nlosv/simulation.json) | 3m缓存阈值、固定高车身ID、20车/技术数、材料和来源说明 |
| `.cwd/src/automotive/examples/sumo_files_v2v_map` | 驱动在自定义项目内自动创建的链接，满足C++示例写死的相对SUMO路径；不是额外一份交通数据 |

自定义场景应让 SUMO 与 RT 使用同一米制 XY 坐标和 Z 向上。连续 `vehN`、对应 `car_N`、显式`<vehicle>`、尺寸和高度一致、有地理投影，都是现有示例的实际假定。车辆退出后的旧网格可能仍留在RT场景；本轮分析排除不活跃通信端点，不等于自动删除其三维几何。

## 15. 换机器 / 从零重建：哪些已经验证，哪些尚未封装

本指南最可靠的路径是继续使用现存三个最终容器，或迁移它们的**最终状态镜像 + work绑定目录**。当前项目没有一份已验证可从空白 Ubuntu 一步生成最终修复环境的 Dockerfile/Containerfile；CARLA 自带 Dockerfile 不是这套 IV-B 环境的构建配方。上游 `sandbox_builder.sh` 会下载可变化分支、安装系统依赖并替换源码，版本恢复不能仅依赖今天重新 clone。

### 15.1 保存和迁移现存环境的建议命令

以下命令由用户在确认对应容器已空闲后执行；本文编写过程中没有提交或导出镜像：

```bash
podman commit van3twin-ivb localhost/van3twin-ready:ivb-final-20261115
podman save -o "$VAN3TWIN_PROJECT/van3twin-ivb-final-20261115.tar" localhost/van3twin-ready:ivb-final-20261115
```

然后另行备份整个 `work` 和本指南/结果文档。`podman save` 不包含 `/workspace` 的挂载数据。新机器 `podman load -i 镜像.tar` 后，应先以新名字创建一个容器，不覆盖原容器；UID/GID需适配新用户。

保留本机UID1000布局的示例：

```bash
podman run -d --name van3twin-manual-new \
  --userns=keep-id --user 1000:1000 \
  --workdir /home/sim/VaN3Twin/ns-3-dev \
  -v "$VAN3TWIN_PROJECT/work:/workspace" \
  localhost/van3twin-ready:ivb-final-20261115 sleep infinity
```

这是迁移方式，不是声称本轮已经在第二台机器完整验证。镜像标签 `ivb-final-20261115` 只有执行上述 commit 后才存在。新主机必须检查权限、LLVM路径、Python环境、二进制/库、场景和8秒短跑，再启动长矩阵。

### 15.2 原始仓库重建的前置材料

上游入口位于 [work/source/VaN3Twin-master/README.md](./work/source/VaN3Twin-master/README.md)、[sandbox_builder.sh](./work/source/VaN3Twin-master/sandbox_builder.sh)。它下载 CTTC 的 ns-3 与 NR，检出 `ns-3-dev-v2x-v0.2` 和 `nr-v2x-dev`，复制 VaN3Twin 模块并配置 CMake。构建还涉及 libxml2、Boost、gRPC/Protobuf、GSL 等系统依赖；CARLA/OpenCDA相关依赖不是IV-B纯SUMO路线的科学必需条件，却可能被仓库整体构建引入。

不能直接复制为“一键复现”的原因：

1. 上游分支会变化；源码树保留了兼容和生命周期修正，旧下载快照、当前实际树、不同模式的模板并不相同。
2. 在模板 `src/automotive/propagation-extended/` 或 `src/sionna/files/` 改代码不一定改变已编译文件；必须核对实际 `src/propagation/model` 等目标。
3. Python RT环境必须锁定上表版本并设置LLVM CPU；仓库给出的GPU/其他Sionna版本路线未在本轮重新验证。
4. 早期基础补丁、interference源文件替换、altitude、诊断、最终修复有顺序和锚点限制；`patch_fixed`对未知源码会主动拒绝。
5. 本轮只读参考导出和最终7文件diff不是整个可构建工具链备份。迁移必须带完整实际树/镜像及work数据。

要从空白机严谨重建，应先固定完整基础树与依赖锁定，再逐阶段应用第11节补丁并核验16项分析测试、观测开关、边界发送和短B/C配对。本文不把尚未在空白机器跑过的依赖安装组合标为已验证。

## 16. 验收：什么时候能说这次手动复现完成

最低运行验收：18个DONE、零FAILED、每次退出0、50秒完成标记、实际5次交互与正确seed、20车10+10；同场景同seed的A3/B/C输入和库/程序一致，模式开关符合定义。

分析验收：六份配对均通过独立接收机总体审计，物理发送×异技术接收机最大副本数1、重复0；实际解码候选无未解释结果；消息标签和字节指纹已收集，分别披露B/C覆盖、同应用内容、同PSDU、严格同时刻和时间偏移。不能只报一个DR百分比。

遮挡验收：混合车流确实出现无线事件上的NLOSv，并报告查询数、可用PHY匹配数、频繁链路/接收群体与阈值敏感性；原场景为空时保持N/A。离线几何可见遮挡不等于无线正式结果已经验证。

交付验收：两张六面板PNG/SVG及样本数JSON、六份配对与遮挡CSV、两份接收层统计、独立汇总Markdown、全部恢复记录。打开图检查空面板、坐标、图例样本数和密度解释；不得以拟合曲线代替原始分布。

本轮权威证据可对照：[final-verification.json](./work/ivb/ivb-fixed/results/final-verification.json)、[analysis-tests.json](./work/ivb/ivb-fixed/results/analysis-tests.json)、[edge-tests.json](./work/ivb/ivb-fixed/results/edge-tests.json)、[observation-A2.json](./work/ivb/ivb-fixed/results/observation-A2.json)、[observation-C.json](./work/ivb/ivb-fixed/results/observation-C.json)、[runtime-recovery.json](./work/ivb/ivb-fixed/results/runtime-recovery.json)。16项分析测试可在宿主机运行，不启动仿真：

```bash
cd "$IVB_FIXED"
python3 -m unittest test_fixed.py test_base_analysis.py
```

即便上述检查通过，论文原地图、精细车型、作者完整“频繁NLOSv”规则、NR场景类和部分参数歧义仍存在；若有RT恢复，还不能声称逐比特可重复。准确结论应是“完成IV-B实验链路及所述本机场景的机制对照”，数值一致性另行判断。

## 附录 A. 早期 SUMO、CARLA/OpenCDA与自定义场景功能验证

这些工作支持平台功能，但不是本轮18组IV-B数据的一部分。运行它们会占用另一套端口和资源；按原专用指南操作，不在IV-B运行中切换源码模式。

| 范围 | 代码和记录 | 作用与边界 |
|---|---|---|
| SUMO/ns-3车辆控制闭环 | [早期复现记录](./VaN3Twin复现记录与组会汇报.md)、[work/results](./work/results) | 验证消息、车辆速度/控制联动；车辆速度与功率对照图说明控制效果，不是IV-B SINR曲线 |
| CARLA + OpenCDA | 同上文档第4节，容器`van3twin-carla`；CARLA `work/CARLA_0.9.12`（需另行安装），OpenCDA位于容器`/home/sim/OpenCDA` | Town06三维车辆、协同驾驶/感知接入；Python3.7 conda环境与IV-B Python3.10虚拟环境分开 |
| CARLA无线示例 | 实际树`src/automotive/examples/v2v-carlaMobility-80211p.cc`、`v2v-carlaMobility-nrv2x.cc` | 分别接入802.11p与NR，属于功能打通，未完成同场景无线数值校准 |
| Town06静态/动态RT | [work/town06-sionna](./work/town06-sionna) | 与真实CARLA位姿、道路和车身结合的RT诊断，独立于SUMO原城市场景 |
| 自定义SUMO/RT演示 | [自定义场景与车辆导入指南](./VaN3Twin自定义场景与车辆导入指南.md) | 4车/1建筑60秒功能验证；几何检查和独立运行有效，不把该性能当20车IV-B结论 |

自定义场景脚本逐文件说明：

| 文件 | 作用 |
|---|---|
| [common.py](./work/custom-scene/common.py) | 共享项目路径、几何/场景读取等辅助代码 |
| [make_demo.py](./work/custom-scene/make_demo.py) | 创建带投影路网、路由和静态建筑的4车演示项目 |
| [make_scene.py](./work/custom-scene/make_scene.py) | 将静态网格和车辆模板写入Sionna XML；会重建目标sionna目录，不在权威资产上执行 |
| [check_scene.py](./work/custom-scene/check_scene.py) | 检查路网投影/位置、网格覆盖、尺寸、车身落地及天线等 |
| [run_custom.sh](./work/custom-scene/run_custom.sh) | 早期自定义项目运行封装；本轮正式20车变体改用run_diagnostics的`--project` |
| [patch_altitude.py](./work/custom-scene/patch_altitude.py) | 向共存示例加入高度参数，详见第12节 |
| [test_los.py](./work/custom-scene/test_los.py) | 对比无遮挡/有遮挡链路的LOS判定，验证首交互位修正 |
| [test_server_fix.py](./work/custom-scene/test_server_fix.py) | 服务端高度、天线与传播修正测试 |

**Town06历史参数与当前源码不同：** 2026-11-03的10秒动态运行日志记录天线2.0 m；当前`run-town06-sionna-dynamic.py`实际`ANTENNA_OFFSET_M=1.5`，docstring却仍写2.0，`run-town06-pilot.sh`输出summary也硬编码2.0。不要直接照当前脚本复跑后宣称复现旧2.0 m条件。若目标是历史条件，应在独立副本中统一实际常量、启动日志与元数据，再检验天线净空；本指南没有擅改这些历史源码或旧结果。

Town06脚本目录中的 `start-town06-carla.sh` 启动CARLA，`ensure-town06.py`确保地图，`export-town06-road-points.py`导出道路点，`merge-rf-static.py`/`prepare-rf-compute.py`准备静态RT几何，`run-town06-sionna.py`启动静态RT，`prepare-town06-dynamic-slots.py`预建车辆槽位，`run-town06-sionna-dynamic.py`/`run_town06_dynamic_support.py`同步动态车体，`run-town06-pilot.sh`启动专用试跑，`observe-vehicles.py`收集运动，`reset-pilot.py`重置。`check-town06-*.py`验证UDP/动态状态，`test-town06-*.py`分别检查LOS、道路反射、端点车体、天线净空、动态槽位、遮挡车体及其运动。它们的文件名对应诊断功能；这些历史输入和输出均封存在该目录及`work/results`，不参与新IV-B矩阵。

## 附录 B. 历史与扩展路线源码逐文件索引

本附录逐一列出文件在本机当前保存版本中的输入、输出和作用。代码索引不代表每份探索脚本都成功运行；最终 IV-B 主实验仍使用 ivb-fixed 工具链。`work/` 在容器内对应 `/workspace/`；表中短输出路径相对项目根目录。

**Town06 高度版本差异：** 历史 2026-11-03 12:58 动态短跑的服务日志写明 2.0 m 天线；当前 `run-town06-sionna-dynamic.py` 的实际常量已是 `ANTENNA_OFFSET_M=1.5`（文件修改时间晚于该次运行），而 docstring 仍写 2.0，`run-town06-pilot.sh` 输出 JSON 也硬编码 2.0。重做历史条件时须核对实际常量和元数据，不能仅凭自动摘要中的 2.0 判定。以下索引按当前源码真实行为记录。

### B.1 Town06历史适配与诊断源码：30文件

|源码文件（绝对路径）|输入 → 输出与实际作用|用途与适用范围|
|---|---|---|
|[check-town06-dynamic-blocker.py](./work/town06-sionna/check-town06-dynamic-blocker.py)|读取道路采样点并连接已启动的动态 Sionna UDP 服务；发送端车、接收端车和第三辆高车的位置，核对 LOS 的 True→False→True 序列；写出 work/results/town06-dynamic-blocker-result.json。结束时发送 SHUTDOWN_SIONNA。|历史几何诊断；要求使用单独的 2.4 m 高车变体，非标定车辆。|
|[check-town06-dynamic-profile.py](./work/town06-sionna/check-town06-dynamic-profile.py)|连接动态 UDP 服务，对位置更新和路径时延查询分别计时，计算中位数；写出 work/results/town06-dynamic-profile-result.json。无需 CARLA/OpenCDA/ns-3，结束时关闭 Sionna 服务。|历史局部性能诊断；不是论文 IV-C 可扩展性实验。|
|[check-town06-dynamic-udp.py](./work/town06-sionna/check-town06-dynamic-udp.py)|读取道路点，经 UDP 放置两端车辆、加入中间车并把它移开；记录损耗、时延和 LOS 到 work/results/town06-dynamic-udp-result.json；检查端车不自遮挡；成功后关闭服务。|历史接口诊断；按旧 2.0 m 净空条件设计，不要求中间普通车一定改变损耗。|
|[check-town06-udp.py](./work/town06-sionna/check-town06-udp.py)|读取道路点与 town06-blockage-result.json；经 UDP 测试 10 m LOS、接收者移动及静态遮挡，核对 actor ID、时延和 LOS；成功写 work/results/town06-udp-check.json，失败写 partial JSON；成功后关闭服务。|历史静态适配器诊断；保留无路径 300 dB/100000 s 占位策略。|
|[ensure-town06.py](./work/town06-sionna/ensure-town06.py)|连接 CARLA 127.0.0.1:2000，核查地图；没有既有车辆时允许切换至 Town06，已有 Town06 则复用；写 work/results/town06-carla-ready.json。|Town06 准备工具；可能切换 CARLA 世界，不是无线统计。|
|[export-town06-road-points.py](./work/town06-sionna/export-town06-road-points.py)|离线读取同目录 Town06-source.xodr，通过 carla.Map 按 10 m 间隔生成路点；写 town06-carla-road-points.json，包含道路/车道/s/位置/偏航角。|几何准备工具；不连接 CARLA 服务。|
|[merge-rf-static.py](./work/town06-sionna/merge-rf-static.py)|读取 rf-compute/scene.xml、PLY 与 conversion-summary.json；拼接顶点并偏移面索引；写 rf-merged/scene.xml、合并 PLY 和 merge-summary.json。|历史地图适配；保留三角面，无简化或焊接；目标目录已存在时拒绝覆盖。|
|[observe-vehicles.py](./work/town06-sionna/observe-vehicles.py)|连接已运行的 Town06，读取当前 actor 及逐帧快照、速度、油门、刹车和灯态；按 --output 写 CSV，按 --ready 写就绪标记。|四联动观测工具；不推进世界时钟、不改控制量。|
|[prepare-car-blocker-test.py](./work/town06-sionna/prepare-car-blocker-test.py)|读取 rf-merged 场景、道路点与 VaN3Twin SionnaSimplifiedCircleScenario 的 car_1.ply；生成一辆位于 10 m LOS 链路中间的金属车代理；写 rf-car-blocker-test/scene.xml、网格及 manifest.json。|历史独立遮挡场景准备；未校准车型，不覆盖静态基线。|
|[prepare-rf-compute.py](./work/town06-sionna/prepare-rf-compute.py)|读取 rf-baseline/scene-rf.xml 与导出 PLY，移除 Sionna 不需要的自定义属性，保留标准顶点属性和三角面；写 rf-compute 场景/网格及 conversion-summary.json，并校验预定数量。|历史导出兼容处理；不是网格简化；已存在目标目录不覆盖。|
|[prepare-town06-dynamic-slots.py](./work/town06-sionna/prepare-town06-dynamic-slots.py)|读取 rf-merged 场景和上游低面数车模板，转换局部坐标，并在 XML 中预建 20 个可移动车辆对象；写 rf-dynamic-slots/scene.xml、网格及 manifest.json。|Town06 动态实验准备；绕过当前 Sionna 1.0.1 不支持 Scene.add(SceneObject) 的限制。|
|[prepare-town06-tall-blocker.py](./work/town06-sionna/prepare-town06-tall-blocker.py)|复制 rf-dynamic-slots 到新 rf-dynamic-tall-blocker；仅将槽位 3 车身垂直放大为 2.4 m，更新 XML 与 manifest.json。|仅车辆遮挡诊断变体；不是标定卡车；已有目标目录不覆盖。|
|[reset-pilot.py](./work/town06-sionna/reset-pilot.py)|输入完成运行的 run_dir；从 CAM 文件名或 ns3.log 提取本轮 actor ID；确认 ns-3 停止、无外部车辆后，停 OpenCDA/Sionna，清理本轮车及附属传感器，并恢复异步模式；保留 Town06 世界。|实验清理工具；会停止服务和删除本轮 actor；不作为运行/性能结果。|
|[run-town06-pilot.sh](./work/town06-sionna/run-town06-pilot.sh)|在容器内接收 2/10/20 秒、指标开关、Sionna 开关和 static/dynamic 参数；启动逐帧观测器和 802.11p 示例；写带时间戳的运行目录、命令/配置快照、CAM/信道 CSV、ns3.log、run-summary.json 和车辆运动汇总。|历史功能短跑驱动；固定 23 dBm、12 Mbps、100% 装备。动态元数据高度硬编码 2.0 m，需与服务实际常量核对；不自动清理服务。|
|[run-town06-sionna-dynamic.py](./work/town06-sionna/run-town06-sionna-dynamic.py)|加载 rf-dynamic-slots（可由 TOWN06_DYNAMIC_SCENE 改写）与上游服务端；将 CARLA actor 动态映射到 20 个槽位，转换 (x,−y,z)/−yaw，移动网格并失效信道缓存；在 UDP 8103 提供信道查询。|实验服务分支；当前 ANTENNA_OFFSET_M=1.5，车身中心偏移 0.9 m、位置阈值 3 m、朝向阈值 1°；与历史 2.0 m 日志和旧 docstring 有差异。未做生命周期删除/标定/Doppler。|
|[run-town06-sionna.py](./work/town06-sionna/run-town06-sionna.py)|动态加载上游 sionna_v1_server_script.py，接管位置与收发路径映射，使用 rf-merged 静态几何和移动天线，在 UDP 8103 返回损耗、时延及 LOS。|历史静态场景服务；天线偏移 1.5 m、位置阈值 0.5 m、最大交互 1，仅镜面反射；不添加动态车身/Doppler/标定材料。|
|[run_town06_dynamic_support.py](./work/town06-sionna/run_town06_dynamic_support.py)|解析 LOC_UPDATE 消息、校验有限数值与 actor ID；提供 CARLA→场景坐标/速度映射、角度差及位置/朝向更新阈值判断；由动态服务导入，无独立结果文件。|动态适配器公共函数；不启动仿真。|
|[start-town06-carla.sh](./work/town06-sionna/start-town06-carla.sh)|在图形 Linux 宿主机刷新共享 X11 授权、检查/启动 van3twin-carla 容器，防止重复 CARLA 进程；启动 Town06 低画质窗口，将输出写 work/results/carla-town06-linked-时间戳.log 并返回 CARLA 退出码。|CARLA 启动工具；依赖既有桌面与容器，不涉及 IV-B 的 SUMO 主实验。|
|[test-town06-antenna-clearance.py](./work/town06-sionna/test-town06-antenna-clearance.py)|加载 rf-dynamic-slots，放置端车和中间车，比较 1.5/1.8/1.85/1.9/2.0 m 天线的直达结果；写 work/results/town06-antenna-clearance-result.json。|历史几何诊断；针对 1.8 m 高未校准代理车顶，不能自动推广到其他车型。|
|[test-town06-blockage.py](./work/town06-sionna/test-town06-blockage.py)|加载 rf-merged 和道路点；先通过 Mitsuba 直达线相交搜索受挡链路，再用 PathSolver 比较 LOS 控制与受挡选例；写 work/results/town06-blockage-result.json。|静态几何交叉核查；只求直达，关闭反射和折射，不是实测精度。|
|[test-town06-car-blocker-motion.py](./work/town06-sionna/test-town06-car-blocker-motion.py)|加载 rf-car-blocker-test 及 manifest；求固定车辆代理挡住 LOS 的结果，再将车横向移开约 8 m 并重算；写 work/results/town06-car-blocker-motion-result.json。|历史单次 SceneObject.position 更新诊断；没有 CARLA/UDP 连续移动闭环。|
|[test-town06-car-blocker.py](./work/town06-sionna/test-town06-car-blocker.py)|加载 rf-car-blocker-test 和 manifest，直接调用 PathSolver 检查预置金属低面数车是否遮挡指定 10 m 链路；写 work/results/town06-car-blocker-result.json。|历史固定车辆遮挡诊断；车辆不移动、网格未校准。|
|[test-town06-dynamic-add.py](./work/town06-sionna/test-town06-dynamic-add.py)|加载静态场景与 car_blocker 网格，尝试 Scene.add(SceneObject) 后计算遮挡和移动；若执行到末尾拟写 work/results/town06-dynamic-add-result.json。|历史 API 探索；当前安装版本不支持该添加方式，不能把源码存在当成测试通过；正式适配改用 XML 槽位。|
|[test-town06-dynamic-slots.py](./work/town06-sionna/test-town06-dynamic-slots.py)|加载 20 预建槽位场景，比较空槽位、槽 1 挡住、槽 2 挡住及两车移开时的直达数；写 work/results/town06-dynamic-slots-result.json。|历史多对象变换诊断；验证 XML 加载后 position/orientation 可更新，不证明车型校准。|
|[test-town06-endpoint-cars.py](./work/town06-sionna/test-town06-endpoint-cars.py)|在 1.5 m 天线高度下，逐步加入发送端车、接收端车和中间车，检查端车自身是否挡住天线直达；写 work/results/town06-endpoint-cars-result.json。|历史车身/天线几何前提诊断；不连接 CARLA/OpenCDA/ns-3。|
|[test-town06-los-compute.py](./work/town06-sionna/test-town06-los-compute.py)|加载移除自定义属性后的 rf-compute/scene.xml，启用 merge_shapes，并检查对象数；在全部模型上方放置相距 10 m 的收发器，求深度 0 直达并核对约 33.356 ns；结果写标准输出。|历史场景加载/时延诊断；非道路车辆场景，不生成 JSON。|
|[test-town06-los-merged.py](./work/town06-sionna/test-town06-los-merged.py)|加载预合并 rf-merged/scene.xml，关闭加载时再合并并检查对象数；在模型上方计算 10 m 直达，核对理论时延；结果写标准输出。|历史预合并几何诊断；不测道路遮挡、不生成 JSON。|
|[test-town06-los.py](./work/town06-sionna/test-town06-los.py)|加载 rf-baseline/scene-rf.xml，在整个模型包围盒上方布置相距 10 m 的收发器，求深度 0 直达并校验传播时延；结果写标准输出。|最初基线加载/直达求解探索；不等于最终道路场景已通过。|
|[test-town06-road-los.py](./work/town06-sionna/test-town06-road-los.py)|读取 rf-merged 场景和同车道 s=10/20 m 路点，做 (x,−y,z) 及 1.5 m 高度转换后求直达；核对距离/光速时延；结果写标准输出。|历史道路坐标及直达时延诊断；不生成独立 JSON。|
|[test-town06-road-reflections.py](./work/town06-sionna/test-town06-road-reflections.py)|读取预合并场景和上述道路点，开启深度 1 镜面反射、10000 采样；解析交互位，列出 LOS/反射时延并核对存在两类路径；写 work/results/town06-road-reflections-result.json。|历史道路多路径诊断；全 concrete、未标定，不包含漫反射/折射。|

### B.2 早期V2I绘图源码：5文件

|源码文件（绝对路径）|输入 → 输出与实际作用|用途与适用范围|
|---|---|---|
|[compare_speed_limits.py](./ivb-code-export/ns-3-dev/results/compare_speed_limits.py)|读取 traffic-on.xml、traffic-on-40.xml、traffic-off.xml；提取 veh5，打印包含停车的平均速度；输出 work/results/veh5-speed-25-40-off.png。|历史单次轨迹图；25/40 km/h 建议与关闭 CAM。|
|[compare_tx_power.py](./ivb-code-export/ns-3-dev/results/compare_tx_power.py)|读取 traffic-on-40.xml 和 traffic-on-40-p0.xml；绘制 veh5 的 23/0 dBm 速度与 40 km/h 参考线；输出 work/results/veh5-power-comparison.png，并打印均速。|历史单车功率对照；不能仅凭速度归因每次丢包。|
|[compare_vehicle_counts.py](./ivb-code-export/ns-3-dev/results/compare_vehicle_counts.py)|读取 traffic-10-40-p23.xml 与 traffic-20-40-p23.xml；绘制 veh8 在 10/20 车下的速度并打印均速；输出 work/results/veh8-10-vs-20.png。|历史自建场景单车图；不是共同 10 车总体均速的计算脚本。|
|[plot_control_events.py](./ivb-code-export/ns-3-dev/results/plot_control_events.py)|解析 control-p0-events.log 的 DENM_RX/DENM_TIMEOUT 与 traffic-on-40-p0-events.xml；输出 work/results/veh5-control-events.png，上图实际速度、下图应用上限和消息事件。|历史 0 dBm 控制时序诊断；区分设定上限与实际速度。|
|[plot_vehicle_speed.py](./ivb-code-export/ns-3-dev/results/plot_vehicle_speed.py)|读取历史 results/traffic-on.xml 与 traffic-off.xml，提取 veh5 的速度（m/s→km/h）；输出共享 work/results/veh5-speed-comparison.png。|历史 V2I 单车应用控制图，CAM on/off。|

### B.3 自定义场景工具源码：8文件

|源码文件（绝对路径）|输入 → 输出与实际作用|用途与适用范围|
|---|---|---|
|[check_scene.py](./work/custom-scene/check_scene.py)|输入项目目录及 --altitude/--antenna/--depth，读取 SUMO 路网/路由和 Sionna 场景；检查投影、连续车辆 ID/模型、道路覆盖、地面净空、车身高度、朝向和射线路径；标准输出 ok/FAIL，失败返回 1。|自定义几何/配置验收工具；不运行 ns-3，不证明无线模型准确。|
|[common.py](./work/custom-scene/common.py)|设置 CPU Mitsuba/LLVM/Dr.Jit 环境；read_vehicles 解析显式 vehicle 路由、核查 veh1…vehN 连续 ID/数量上限；由生成/检查脚本导入，无独立输出。|工具公共设置；不是仿真入口。|
|[make_demo.py](./work/custom-scene/make_demo.py)|输入新项目目录，写建筑/地面 PLY、环形 SUMO 节点/边、4 车路由和配置，调用 netconvert 并写入投影；输出 demo 的 static/ 和 sumo/ 输入。|演示场景生成器；还需 make_scene.py 生成 Sionna 场景。|
|[make_scene.py](./work/custom-scene/make_scene.py)|输入项目目录、--default 车辆 PLY、可选 --type 和 --yaw；按材料文件名和车辆路由生成 sionna/scene.xml、静态及逐车网格；校验 5.89 GHz 材料可用性。|可复用生成工具；会重新生成项目 sionna/，旧生成目录内手改内容不保留；默认车先停地下。|
|[patch_altitude.py](./work/custom-scene/patch_altitude.py)|输入 ns-3 根目录，修改 coexistence 示例增加 --altitude 并传给 TraCI；保留上游默认 1.5 m；已包含 altitude 时退出，不重复写入。|早期单文件补丁；最终修正版已包含相应能力，不能作为最终完整补丁的替代。|
|[run_custom.sh](./work/custom-scene/run_custom.sh)|输入项目/配置 A,A2,B,C/运行名/秒数/种子/交互次数/时限；建立独立工作目录及 SUMO 链接，按配置启动旧代理和 ns-3；写 runs/运行名/ns3.log、rx.csv、PRR CSV、代理/重启日志及 DONE。|历史通用场景驱动；实际物理实现取决于当前容器二进制，不是冻结版本。固定共享端口；未提供最终指纹/独立物理派发审计。|
|[test_los.py](./work/custom-scene/test_los.py)|输入演示项目及可选深度，分别计算 clear/blocked 链路，对比上游“任意交互槽等于0”和正确“首交互槽等于0”的 LOS 判断，打印路径、损耗和标记。|历史 LOS 判定错误定位；坐标是演示项目专用，不应原样用于任意地图。|
|[test_server_fix.py](./work/custom-scene/test_server_fix.py)|输入 demo 项目/输出目录及修复环境变量，启动旧代理；通过 UDP 查询 clear/blocked 并与直接 Sionna 计算比较，强制 kill -9 服务进程再检查重启后的结果与 restarts.txt。|历史修复/故障注入诊断；会查找并强杀匹配 sionna_server.py 的进程，应在独立诊断环境使用；非日常正式实验入口。|



## 附录 C. 对照阅读与最终交付

- [全阶段复现结果总报告与曲线详解](./VaN3Twin复现结果总报告与曲线详解.md)
- [本轮修正、操作与参数记录](./VaN3Twin第IV-B节修正与5次交互复现记录.md)
- [本轮最终数值与图表](./VaN3Twin第IV-B节修正版实验结果.md)
- [旧轮诊断操作记录](./VaN3Twin后续DR与车辆遮挡补做操作记录.md)
- [旧轮诊断结果](./VaN3Twin补充DR与车辆遮挡实验结果.md)
- [早期IV-B手动指南](./VaN3Twin第IV-B节手动运行指南.md)：部分命令、参数与结论已被本指南更新，保留用于历史追溯。

本指南编写时完成了环境/源码核对、24个Bash代码块的语法检查、4个Python heredoc的解析，以及独立汇总代码的隔离执行验证；没有再启动长仿真，也没有改写正式实验数据。全新目录的手动调度和独立汇总命令按现有已验证单次驱动、分析接口和正式结果结构编写；空白机器重建与新一批18次运行尚需由执行者按上述验收条件实际验证。
