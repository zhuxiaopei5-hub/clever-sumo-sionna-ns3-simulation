# VaN3Twin 论文 IV-B 复现

本目录保存 802.11p 与 NR-V2X 共存实验。正式结果采用修正重复干扰注入后的版本，包含两种场景、A3 / B / C 三组配置和三个种子，共 18 次运行。每次 50 秒，射线最大交互次数为 5。场景和统计口径仍有差异，结果用于比较机制，无法据此认定论文所有数值均已重现。

- [复现结果与曲线详解](./VaN3Twin复现结果总报告与曲线详解.md) 介绍图表、指标和实验边界。
- [修正版实验结果](./VaN3Twin第IV-B节修正版实验结果.md) 和 [最终统计](./work/ivb/ivb-fixed/results/) 记录正式运行的结果。
- [完整手动复现指南与源码说明](./VaN3Twin完整手动复现指南与源码说明.md) 介绍环境、编译、运行、分析和验收。
- [修正记录](./VaN3Twin第IV-B节修正与5次交互复现记录.md) 记录补丁和历史版本差异。

## 从原始日志重新计算

在仓库根目录执行以下命令。第一条 Python 命令使用标准库核对 55 份核心源码、5 个分析脚本和 18 个压缩包。第二条命令运行分析单元测试。

```bash
cd 复现
python3 -B tools/review_ivb.py
(cd work/ivb/ivb-fixed && python3 -B -m unittest test_base_analysis test_fixed)
```

如需复算，继续在 `复现/` 下运行。解压需要 GNU tar、zstd 和约 3 GiB 可用空间。请为每次复算选择一个尚未创建的输出目录。

```bash
python3 -B tools/review_ivb.py --output local-review --jobs 2
```

脚本将 [18 个正式运行包](./evidence/) 解压到 `local-review/runs/`，按场景和种子对六对 B/C 运行重算接收、干扰和遮挡指标，将 JSON 和 CSV 与留存结果核对。查看 `local-review/results/` 可获得每组的统计表。A3 的原始记录一并解压供查阅。此步骤复用原始日志，不会启动仿真器。

如需同时重画两张 SINR 图并核对绘图统计，在安装了 NumPy 和 Matplotlib 的 Python 环境中运行以下命令。

```bash
python3 -B tools/review_ivb.py --output local-figures --jobs 2 --plot
```

## 从源码运行

[正式实验代码](./work/ivb/ivb-fixed/) 中的 `run_matrix.py` 负责运行矩阵，`run_diagnostics.py` 组织单轮实验，`sionna_proxy.py` 和 `sionna_server.py` 处理信道请求。[补丁文件](./work/ivb/ivb-fixed/patched-source/) 与 [核心源文件清单](./work/ivb/ivb-fixed/source-reference/manifest.json) 可用于核对 C++ 版本。

[ns-3 源码树](./ivb-code-export/ns-3-dev/) 取自同仓库 ClEVER 打包时保存的 VaN3Twin 源码快照，已按正式实验清单核对其中 55 个文件。其 `results/` 保留早期实验结果。[上游项目快照](./work/source/VaN3Twin-master/) 供追溯版本。

手动指南保留原机器的路径和容器名。换机器时把项目根目录设为本目录，将 `work/` 挂载到容器的 `/workspace`，在容器的 `/home/sim/VaN3Twin/ns-3-dev` 准备源码并按指南编译。原始日志另存于 `evidence/`，指南中读取正式运行完整日志的命令应指向解压后的 `local-review/runs/`。建议新仿真使用独立输出目录。

仓库未包含容器镜像、虚拟环境、编译产物、CARLA 安装包、Town06 大型地图缓存及部分早期探索运行的原始日志。从头运行联合仿真需要另行准备相应依赖，离线复核 IV-B 无需 CARLA。
