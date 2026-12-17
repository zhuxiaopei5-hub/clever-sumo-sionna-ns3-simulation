# VaN3Twin 第 IV-B 节手动运行指南

复现论文第 IV-B 节的 802.11p / NR-V2X 共存实验：20 辆车（10 + 10），SUMO 提供车辆运动，Sionna 提供射线追踪。

> 约定：`zxp$` 表示宿主机终端，`sim$` 表示容器内终端。只复制提示符后面的命令。

## 1. 开始之前

**目录对应关系**

| 宿主机 | 容器内 |
|---|---|
| `~/Documents/Codex/2026-10-25/https-github-com-drivex-devs-van3twin/work` | `/workspace` |
| `work/ivb/` | `/workspace/ivb/`（脚本和结果） |
| 无（只在容器内） | `/home/sim/VaN3Twin/ns-3-dev`（已打补丁并编译） |

**容器**

| 容器 | 用途 |
|---|---|
| `van3twin-ivb` | 手动运行、基线组 A 和 A2 |
| `van3twin-ivb-b`、`van3twin-ivb-c` | 自动脚本的并行通道 |
| `van3twin-carla` | Town06 环境，这里的实验不用它 |

**注意事项**

- **不要和正在运行的自动实验抢容器。** 手动运行时用 `van3twin-ivb`。开始前先确认它空闲（第 2 节）。
- 同一个容器里同一时间只能跑一个实验，因为端口 8103（Sionna）和 3400（SUMO）是固定的。要并行就用不同的容器。
- 关闭系统自动休眠，不要合上笔记本盖子。
- **不要删除这些容器。** `--altitude` 补丁和编译结果在容器里，重建容器后要重新打补丁（见导入指南第 4 节）。本指南只适用于这台已配好环境的机器，不包含从零搭建环境的步骤。

## 2. 检查环境

```bash
podman ps --format '{{.Names}} {{.Status}}' | grep ivb
```

如果 `van3twin-ivb` 没有运行：

```bash
podman start van3twin-ivb
```

确认容器里没有实验在跑：

```bash
podman exec van3twin-ivb bash -c 'ps -eo pid,etimes,%cpu,comm | grep -E "python|ns3-dev" | grep -v defunct'
```

没有输出就表示空闲。

## 3. 五种配置

与论文对比时用 A3、B、C。A 和 A2 是我们增加的对照。

| 组别 | 含义 | 是否需要 Sionna | 关键设置 |
|---|---|---|---|
| A | vanilla ms-van3t，随机 LOS | 否 | `--interference=false` |
| A2 | ms-van3t + 共存模块，随机 LOS | 否 | `--interference=true` |
| A3 | vanilla ms-van3t，LOS 来自 Sionna，功率用 3GPP（对应论文的原版配置） | 是 | `--interference=false`，加 Sionna 参数，且设置 `VAN3TWIN_LOS_ONLY=1` |
| B | ms-van3t + 共存模块，LOS 来自 Sionna，功率用 3GPP | 是 | `--interference=true`，加 Sionna 参数，且设置 `VAN3TWIN_LOS_ONLY=1` |
| C | VaN3Twin 完整配置 | 是 | `--interference=true`，加 Sionna 参数 |

## 4. 方式一：一条命令跑一组（推荐）

`run_one.sh` 通过 `sionna_proxy.py` 启动和关闭 Sionna 服务端。服务端崩溃或卡死时，代理会启动新的服务端并接着跑，不用从头开始（记录在 `restarts.txt`）。

```text
run_one.sh <组别> <结果分组名> <仿真秒数> <种子> <最大交互次数> [每次运行的时限，默认 14400 秒]
```

**一定要带修正参数。** 汇报里的结果都带 LOS 和天线高度修正（节点和天线都在 1.8 m，车身贴地）。不带这些 `-e` 参数时，保持的是上游行为，结果不能和汇报对比。

**先跑 10 秒的快速测试，确认环境正常：**

```bash
podman exec -e NODE_ALTITUDE=1.8 -e VAN3TWIN_ANTENNA_Z=1.05 -e VAN3TWIN_NODE_Z_IS_ANTENNA=1 -e VAN3TWIN_FIX_LOS=1 -e VAN3TWIN_NO_VELOCITY=1 van3twin-ivb bash /workspace/ivb/run_one.sh C manual-test 10 1 3
```

看到 `manual-test/C-seed1 done: exit=0` 就说明正常。这一步只用来确认能跑通，不要看 PRR，短跑的 PRR 不可靠。

使用 `NODE_ALTITUDE` 的容器需要先打 `--altitude` 补丁，详见导入指南第 4 节。`van3twin-ivb`、`-b`、`-c`、`-e2e` 都已打好。

**正式运行示例（50 秒，种子 1，3 次交互）：**

```bash
podman exec -e NODE_ALTITUDE=1.8 -e VAN3TWIN_ANTENNA_Z=1.05 -e VAN3TWIN_NODE_Z_IS_ANTENNA=1 -e VAN3TWIN_FIX_LOS=1 -e VAN3TWIN_NO_VELOCITY=1 van3twin-ivb bash /workspace/ivb/run_one.sh A3 manual-50s 50 1 3 86400
```

```bash
podman exec -e NODE_ALTITUDE=1.8 -e VAN3TWIN_ANTENNA_Z=1.05 -e VAN3TWIN_NODE_Z_IS_ANTENNA=1 -e VAN3TWIN_FIX_LOS=1 -e VAN3TWIN_NO_VELOCITY=1 van3twin-ivb bash /workspace/ivb/run_one.sh B manual-50s 50 1 3 86400
```

```bash
podman exec -e NODE_ALTITUDE=1.8 -e VAN3TWIN_ANTENNA_Z=1.05 -e VAN3TWIN_NODE_Z_IS_ANTENNA=1 -e VAN3TWIN_FIX_LOS=1 -e VAN3TWIN_NO_VELOCITY=1 van3twin-ivb bash /workspace/ivb/run_one.sh C manual-50s 50 1 3 86400
```

这三条要依次运行，或换用 `van3twin-ivb-b`、`van3twin-ivb-c` 并行。把组别换成 `A` 或 `A2` 就是两个对照组。最后的 `86400` 是时限（秒），默认的 4 小时对长跑可能不够。

结果保存在 `work/ivb/runs/manual-50s/<组别>-seed<种子>/`。已完成的组会自动跳过。同一种子下的 DR 需要 B、C 都用相同的修正参数。

**参考耗时（本机 CPU，三路并行时实测）：**

| 配置 | 50 秒仿真 |
|---|---|
| A、A2 | 约 1 分钟 |
| A3 | 约 1.5 小时 |
| B、C，3 次交互 | 约 1.5～1.9 小时 |
| B、C，5 次交互 | 约 2.3 小时 |

## 5. 方式二：跑完整实验矩阵

**现有结果已经跑完，用同一个分组名再运行会全部跳过。** 想自己重跑一遍，要指定新的名称，比如 `redo`：

```bash
bash ~/Documents/Codex/2026-10-25/https-github-com-drivex-devs-van3twin/work/ivb/run_matrix_fixed.sh redo
```

```bash
bash ~/Documents/Codex/2026-10-25/https-github-com-drivex-devs-van3twin/work/ivb/run_a3.sh redo-d3-50s
```

第一条约 6 小时，第二条约 1.5 小时，**跑完第一条再跑第二条**，因为它们用同样的容器和端口。

第一条带 LOS 和天线高度修正，先跑 A、A2，再用三个容器并行跑 B、C（各 3 个种子），最后各跑 1 个种子的 5 次交互。第二条跑 A3 的 3 个种子。结果在 `runs/redo-d3-50s/` 和 `runs/redo-d5-50s/`。不写名称时，默认用 `fix`，也就是现有结果所在的 `runs/fix-d3-50s/` 和 `runs/fix-d5-50s/`。旧的 `run_matrix.sh` 不带修正，结果在 `runs/d3-50s/`。

中断后再运行同一条命令即可，已完成的组会跳过。**如果它已经在运行，不要再启动第二个。**

## 6. 方式三：两个终端完全手动

想亲眼看到服务端和 ns-3 的输出时用这种方式。它不带修正，结果不能和汇报对比，只适合用来观察流程。下面以 C 组为例。

**终端 1：启动 Sionna 服务端**

```bash
podman exec -it van3twin-ivb bash
```

```bash
export DRJIT_LIBLLVM_PATH=/lib/x86_64-linux-gnu/libLLVM-14.so.1 CUDA_VISIBLE_DEVICES=-1 TF_CPP_MIN_LOG_LEVEL=3
```

```bash
/home/sim/venvs/sionna101/bin/python -u /workspace/ivb/sionna_server.py 3
```

最后的 `3` 是最大交互次数。等到出现 `Setup complete` 再进行下一步。

**终端 2：启动 ns-3**

```bash
podman exec -it van3twin-ivb bash
```

如果跑 B 组，先执行这一行；跑 C 组则跳过：

```bash
export VAN3TWIN_LOS_ONLY=1
```

```bash
bash /workspace/ivb/run_case.sh manual-hand/C-seed1 50 1 --interference=true --sionna=true --sionna-local-machine=true --sionna-server-ip=127.0.0.1
```

运行过程中 ns-3 的输出写入日志，可以开第三个终端查看：

```bash
podman exec van3twin-ivb tail -f /workspace/ivb/runs/manual-hand/C-seed1/ns3.log
```

结束时会打印 `exit=0 wall=...`。然后回到终端 1 按 `Ctrl+C` 停止服务端。每次运行都要重启服务端，避免上一次的车辆状态残留。

**这种方式的限制：**

- 这种方式不经过代理：服务端崩溃后 ns-3 会一直等待，不会自己退出。如果终端 1 已经报错退出，请在终端 2 按 `Ctrl+C`，然后重跑。
- 也不带修正。长时间运行请用方式一或方式二。
- `run_case.sh` 不会创建 `DONE` 文件，而 `analyze.py` 只统计有 `DONE` 的运行。确认日志里有 `Simulation time:` 后再手动标记：

```bash
podman exec van3twin-ivb touch /workspace/ivb/runs/manual-hand/C-seed1/DONE
```

## 7. 查看进度

```bash
cd ~/Documents/Codex/2026-10-25/https-github-com-drivex-devs-van3twin/work/ivb/runs
```

每组的状态和已完成的射线追踪次数：

```bash
for d in fix-d3-50s/* fix-d5-50s/*; do [ -d "$d" ] && echo "$d done=$([ -f $d/DONE ] && echo y || echo n) rays=$(cat $d/server-*.log 2>/dev/null | grep -a -c 'Ray tracing took') restarts=$(cat $d/restarts.txt 2>/dev/null | wc -l)"; done
```

当前的仿真进度（看最新接收时间，单位是秒）：

```bash
awk -F, 'NR>1{t=$1}END{print t/1e6}' fix-d3-50s/C-seed1/rx.csv
```

## 8. 查看结果

```bash
cd ~/Documents/Codex/2026-10-25/https-github-com-drivex-devs-van3twin/work/ivb
```

```bash
python3 analyze.py runs/fix-d3-50s
```

手动运行的结果同样可以统计：

```bash
python3 analyze.py runs/manual-50s
```

输出包括三部分：

| 部分 | 含义 |
|---|---|
| PRR | 每组 802.11p 和 NR-V2X 的平均 PRR |
| SINR | 接收成功的包的 SINR 均值、标准差和 NLOS 占比（A、A2 不接 Sionna，占比显示 `n/a`） |
| Packet-reception DR | 相同种子下两组之间的逐包不一致比例 |

不要比较不同种子之间的 DR：种子会改变消息的生成时间，逐包记录对不上，算出来会虚高到约 0.85。

**每次运行的文件：**

| 文件 | 内容 |
|---|---|
| `run.txt` | 退出码、运行时长和参数（以 `started` 开头表示没有正常结束） |
| `DONE` | 运行已完成（由 `run_one.sh` 创建） |
| `ns3.log` | ns-3 输出，包括 PRR |
| `rx.csv` | 逐包接收记录，只包含成功接收的包 |
| `prr_11p.csv`、`prr_nrv2x.csv` | 每辆车的 PRR 和时延 |
| `server-N.log` | 第 N 个 Sionna 服务端进程的日志 |
| `restarts.txt` | 服务端重启记录：时间、原因和当时的请求 |
| `proxy.log` | 代理的输出；放弃运行时原因写在这里 |

## 9. 怎么判断结果是否符合论文

重点看趋势，不要求数字相同：

| 指标 | 论文 | 判断标准 |
|---|---|---|
| NR-V2X PRR | A 97%，B 93%，C 84% | 是否依次下降 |
| SINR 分布 | ms-van3t 双峰，VaN3Twin 近高斯 | 分布形状（需要画图） |
| Packet-reception DR（B vs C） | 一般场景 30.56% | 量级是否接近 |

论文的两个 ms-van3t 配置都注入了射线追踪的 LOS，所以和论文比较时用 A3 组（无共存模块、注入 LOS），不要用随机 LOS 的 A 组。A3 组的运行方式和 B 组相同，用 `run_one.sh A3 ...` 或 `bash run_a3.sh`（三路并行，每路约 1.5 小时）。

只仿真几秒时，802.11p 的 PRR 可能显示为 0，这不代表结果有问题。要看 PRR，至少仿真 20 秒以上。

SINR 分布图用下面的命令生成，图保存在 `runs/fix-d3-50s/sinr.png`，各组的峰值会打印在终端：

```bash
podman exec van3twin-ivb /home/sim/venvs/sionna101/bin/python /workspace/ivb/plot_sinr.py /workspace/ivb/runs/fix-d3-50s /workspace/ivb/runs/fix-d3-50s/sinr.png
```

## 10. 常见问题

| 现象 | 原因和处理 |
|---|---|
| 弹出 SUMO 崩溃提示，或日志末尾有 `malloc_consolidate`、`Quitting (on error)` | 看起来是 SUMO 退出时的问题，发生在统计输出之后。可以关掉提示，但要确认日志里有 `Simulation time:` |
| 弹出 Python 崩溃提示，日志有 `queue.cpp:356: remain == 1` | Sionna 服务端崩溃，根因未查明，限制线程数也修不好。代理会自动换一个服务端接着跑，并记入 `restarts.txt`，可以关掉提示 |
| 服务端报 `seed(): incompatible function arguments` | 直接运行了上游脚本，它的默认值是浮点数。请改用 `sionna_server.py` |
| ns-3 长时间没有进展 | 代理会在 `STALL_LIMIT` 秒（默认 300）没有回复时换掉服务端，先查看 `restarts.txt` 和 `proxy.log` |
| 提示端口被占用 | 这个容器里已有实验在跑或有残留进程。等它结束，或运行 `podman restart -t 2 van3twin-ivb`（会中止这个容器里的所有实验） |
| `run_one.sh` 提示 `already done` | 这组已完成。想重跑就换一个分组名，这样旧结果不会被覆盖 |

## 11. 从头重建环境（环境丢失时）

这些步骤已经做过，通常不用再做。镜像 `van3twin-ready:ivb-built` 已包含全部修改，所以优先直接用它新建容器：

```bash
cd ~/Documents/Codex/2026-10-25/https-github-com-drivex-devs-van3twin/work
```

```bash
podman run -d --name van3twin-ivb --userns=keep-id --user 1000:1000 -v "$PWD":/workspace --memory=9g localhost/van3twin-ready:ivb-built sleep infinity
```

如果连这个镜像也没有了，就从 Town06 容器重新生成：

```bash
podman commit --pause=false van3twin-carla localhost/van3twin-ready:ivb-base
```

```bash
podman run -d --name van3twin-ivb --userns=keep-id --user 1000:1000 -v "$PWD":/workspace --memory=9g localhost/van3twin-ready:ivb-base sleep infinity
```

```bash
podman exec -it van3twin-ivb bash
```

然后在容器内依次执行：

```bash
cd /home/sim/VaN3Twin/ns-3-dev
```

```bash
python3 /workspace/ivb/patch_coexistence_example.py src/automotive/examples/v2v-coexistence-80211p-nrv2x.cc
```

```bash
python3 /workspace/ivb/patch_los_only.py src
```

```bash
bash ./switch_ms-van3t-interference.sh on
```

```bash
./ns3 build -j 8 v2v-coexistence-80211p-nrv2x
```

**不要在 `van3twin-carla` 里执行切换和编译。** 干扰模式会修改 ns-3 源码，影响 Town06 实验。

## 12. 与论文的已知差异

汇报结果时需要说明：

| 项目 | 论文 | 这里 |
|---|---|---|
| 最大交互次数 | 5 | 主实验 3，另有 1 个种子用 5 做对比 |
| 场景 | 由 OpenStreetMap 建模的城市场景（未公开细节） | 仓库自带的 `SionnaCircleScenario` |
| 仿真时长、重复次数 | 未说明 | 50 秒，3 个种子 |
| A 组 LOS | 文字未明确是否注入 | 随机 LOS |
| 计算设备 | RTX 3090 | CPU |
| 干扰者检测 DR、可解码性 DR | 有 | 暂未统计，需要给共存模块补充日志 |
