# VaN3Twin 自定义场景与车辆导入指南

本指南说明如何把你自己的三维场景和车辆放进 VaN3Twin 仿真。

| 环节 | 本地验证情况 |
|---|---|
| 工具脚本、SUMO 路网、`check_scene.py`、不带射线追踪的完整运行 | 已用演示场景实测，结果见[第 12 节](#12-验证记录) |
| 带射线追踪的完整运行（C 组） | 演示场景 60 秒已跑通，PRR 有效，见[第 12 节](#12-验证记录) |
| CPU 上长时间运行 | Sionna 服务端仍会随机崩溃，现在由代理自动恢复，见[第 11 节](#11-已知问题) |
| Sionna 给出的 LOS 标记 | 上游有错误，`run_custom.sh` 已默认修正，见[第 11 节](#11-已知问题) |
| Blender 建模和导出 | **未实测**：本机没有安装 Blender，步骤来自项目 README 和通用做法，第一次操作请用 `check_scene.py` 把关 |
| CARLA 路线 | 只完成过 Town06 的功能性打通，无线电结果未校准，见[第 10 节](#10-carla--opencda-路线) |

## 1. 先选路线

| | SUMO 路线（推荐先做） | CARLA + OpenCDA 路线 |
|---|---|---|
| 车辆运动来源 | SUMO 路由文件 | CARLA 和 OpenCDA |
| 适合 | 通信研究、与第 IV-B 节对比 | 需要自动驾驶感知或控制闭环 |
| 工具支持 | 本指南的脚本可以直接用 | 需要改 Town06 的适配脚本 |

第 2 到第 9 节讲 SUMO 路线。即使最终要用 CARLA，也建议先用 SUMO 路线确认场景本身没问题。

## 2. 整体流程

```text
路网 map.net.xml ─┐
路由 cars.rou.xml ┼─→ ns-3 示例程序 ──UDP：车辆位置、信道查询──→ Sionna 服务端
配置 map.sumo.cfg ┘                                               ↑
                                                                scene.xml
静态网格 static/*.ply ─┐                                            ↑
车辆模板 car.ply ──────┴─→ make_scene.py ───────────────────────────┘
```

**最重要的一点：Sionna 直接使用 SUMO 的 `x, y` 坐标，中间没有任何转换。** 所以三维场景必须建在 SUMO 路网的坐标系里，否则车辆会跑到建筑里或场景外。

## 3. 必须遵守的规则

这些规则来自源码，违反时大多不会明确报错，只会让结果悄悄出错。

| 规则 | 原因 | 违反的后果 |
|---|---|---|
| 车辆 ID 是连续的 `veh1`…`vehN` | 示例按编号创建节点，服务端把 `vehN` 对应到 `car_N` | 运行失败，或车辆没有网格 |
| 每辆车都有 `car_N` 网格 | Sionna 1.0.1 不支持运行时添加物体，只能移动 XML 里已有的 | 只打印 `ERROR: no car_N`，这辆车不产生遮挡 |
| 路由用显式 `<vehicle>`，不用 `<flow>` 或 `<trip>` | 示例只统计 `//vehicle` | 节点数量错误 |
| `N` 不超过 255 | 循环变量是 `uint8_t` | 死循环 |
| 路网要有地理投影 | PRR 统计用经纬度算距离 | **PRR 全部为 0**，演示时实际遇到过 |
| 静态物体名字不含 `car` | 服务端用正则 `car` 排除网格合并 | 物体不被合并，运行变慢 |
| 车辆跑完全程不离开仿真 | 服务端不会移除离开的车辆 | 车辆网格停在最后位置，变成障碍物 |
| 尺寸单位是米，Z 轴朝上 | Sionna 的约定 | 几何比例和方向错误 |

奇数编号的车辆使用 NR-V2X，偶数编号使用 802.11p，所以车辆总数决定两种技术的比例。

### 车辆高度和天线高度

上游服务端把**车辆包围盒的中心**移动到 `(x, y, 节点高度)`，天线放在 `节点高度 + 天线偏移`。而 ns-3 的 3GPP 模型直接把节点高度当作天线高度。所以不能只调一个高度：用节点高度 0.75 m 时车身位置对了，但 A、A2、B 组的 3GPP 天线会变成 0.75 m。

本指南的工具这样处理：**节点高度就是天线高度**，服务端把车身中心放在它下方 `ANTENNA` 处。

| 参数 | 含义 | 上游默认 | 本指南工具默认 |
|---|---|---|---|
| `ALTITUDE`（`--altitude`） | ns-3 节点高度，也是天线离地高度 | 1.5 m | 1.8 m |
| `ANTENNA` | 天线相对车辆中心的偏移 | 1.5 m | 1.05 m |
| 车辆中心高度 | 工具：`ALTITUDE − ANTENNA` | 1.5 m | 0.75 m |
| 射线追踪中的天线高度 | 工具：`ALTITUDE` | 3.0 m | 1.8 m |

对 1.5 m 高的车，上游默认值会让车身悬空 0.75 m（车身范围 z = 0.75…2.25 m），这是用 `check_scene.py` 实测到的。

建议这样设置：

```text
ALTITUDE = 目标天线高度
ANTENNA  = ALTITUDE − 车高 / 2
```

例如车高 1.5 m、天线 1.8 m，就用 `ALTITUDE=1.8`、`ANTENNA=1.05`。

## 4. 准备环境

所有命令都在容器里运行。`van3twin-ivb-e2e` 是已经打好 `--altitude` 补丁的测试容器。主目录的 `work/` 对应容器内的 `/workspace`。

如果容器已被删除，用下面的命令重建：

```bash
podman run -d --name van3twin-ivb-e2e --userns=keep-id --user 1000:1000 -v "$PWD/work:/workspace:Z" --workdir /home/sim/VaN3Twin/ns-3-dev localhost/van3twin-ready:ivb-built sleep infinity
```

然后打补丁并重新编译，约需几分钟：

```bash
podman exec van3twin-ivb-e2e bash -c 'cd /home/sim/VaN3Twin/ns-3-dev && python3 /workspace/custom-scene/patch_altitude.py . && ./ns3 build -j 6 v2v-coexistence-80211p-nrv2x'
```

进入容器并设置 Python 路径。后面的命令默认都在这个 shell 里执行：

```bash
podman exec -it van3twin-ivb-e2e bash
```

```bash
cd /workspace/custom-scene
```

```bash
PY=/home/sim/venvs/sionna101/bin/python
```

建模工具：项目 README 指定 **Blender 3.6.22** 和 [mitsuba-blender](https://github.com/mitsuba-renderer/mitsuba-blender) 插件。Blender 装在主机上即可，容器不需要。

## 5. 先跑通演示

先用演示场景确认工具链正常，之后替换成你的文件时，出问题就容易定位。

生成项目，其中有一栋建筑和一条环形路，4 辆车：

```bash
$PY make_demo.py demo
```

生成 `scene.xml`：

```bash
$PY make_scene.py demo --default /home/sim/VaN3Twin/ns-3-dev/src/sionna/scenarios/SionnaCircleScenario/meshes/car_1.ply
```

检查：

```bash
$PY check_scene.py demo
```

运行不带射线追踪的基线，只需几秒：

```bash
bash run_custom.sh demo A2 a2 60 1 3 600
```

运行完整的 VaN3Twin，需要几分钟。服务端崩溃时会自动恢复（见第 11 节）：

```bash
bash run_custom.sh demo C c 60 1 3 1800
```

## 6. 项目目录

自己的项目照这个结构放，建议放在 `work/custom-scene/<项目名>/`：

```text
my-project/
├── sumo/
│   ├── map.net.xml      # 路网，文件名固定
│   ├── cars.rou.xml     # 路由，文件名固定
│   └── map.sumo.cfg     # 配置，文件名固定
├── static/              # 你提供的静态网格
│   ├── Ground-itu_concrete.ply
│   ├── BuildingA-itu_brick.ply
│   └── BuildingA-itu_glass.ply
├── sionna/              # make_scene.py 生成，每次会被整个覆盖
└── runs/                # 运行结果
```

**注意：** `make_scene.py` 每次都会删除并重建 `sionna/`，不要把手工修改放在里面。

## 7. 第一步：路网和车辆路由

### 7.1 生成路网

**从 OpenStreetMap 导出（推荐）。** 这样路网自带投影：

```bash
netconvert --osm-files my.osm --output-file my-project/sumo/map.net.xml --geometry.remove --roundabouts.guess --ramps.guess --junctions.join --tls.guess-signals --no-turnarounds
```

**手工绘制（netedit 或节点、边文件）。** 这样默认**没有投影**，需要把 `map.net.xml` 里的 `<location>` 改成带投影的版本，否则 PRR 为 0：

```xml
<location netOffset="-394175.96,-4989734.74" convBoundary="0,0,200,100" origBoundary="7.65,45.05,7.68,45.08" projParameter="+proj=utm +zone=32 +ellps=WGS84 +datum=WGS84 +units=m +no_defs"/>
```

`make_demo.py` 就是这样处理的。如果场景与真实地点无关，可以直接套用这一行。

### 7.2 记下坐标范围

打开 `map.net.xml` 查看 `<location>`：

- `convBoundary`：路网的 `x, y` 范围，场景要覆盖这个范围。上游示例的地面比它每边多出 10 m。
- `netOffset`：投影坐标到路网坐标的偏移，换算关系是 `x_路网 = x_UTM + netOffset_x`，`y` 同理。

### 7.3 编写路由

```xml
<routes>
  <vType id="Car" accel="3" decel="6" length="4.4" width="1.8" height="1.5" maxSpeed="14"/>
  <route id="ring" edges="s e n w" repeat="50"/>
  <vehicle id="veh1" type="Car" depart="0" route="ring"/>
  <vehicle id="veh2" type="Car" depart="10" route="ring"/>
</routes>
```

要点：

- `vType` 的尺寸要和三维模型一致，否则跟车距离和看到的车身不符。
- 环形路用 `repeat` 让车一直跑。非环形路可以参考上游 `sumo_files_v2v_map/rerouter.add.xml` 的 rerouter 做法。
- 上游的 `vehicleFlow.py` 可以批量生成 `<vehicle>` 条目。
- `map.sumo.cfg` 的步长保持 0.1 s，结束时间要大于仿真时长。

```xml
<configuration>
  <input><net-file value="map.net.xml"/><route-files value="cars.rou.xml"/></input>
  <time><begin value="0"/><end value="600"/><step-length value="0.1"/></time>
</configuration>
```

单独验证路由，确认没有车辆被丢弃：

```bash
sumo -c my-project/sumo/map.sumo.cfg --end 120 --no-step-log
```

## 8. 第二步：静态场景和车辆模型

### 8.1 让场景和路网对齐

| 情况 | 做法 |
|---|---|
| 真实地点，有 UTM 或经纬度模型 | 整体平移：`x_场景 = x_UTM + netOffset_x`，`y` 同理 |
| 从 OSM 建模（如 Blender 的 GIS 插件） | 记录插件使用的原点，再按上式换算到路网坐标 |
| 虚构场景 | 先建模型，再让路网的 `x, y` 落在模型坐标系里，比如 `netconvert --offset.disable-normalization true` |

对齐不需要肉眼判断，第 9 节的 `check_scene.py` 会逐点检查道路是否落在地面上。

### 8.2 在 Blender 中处理静态物体

1. 将单位设为米，确认 Z 轴朝上。
2. 选中物体后按 `Ctrl+A` 应用旋转和缩放，否则导出的尺寸可能不对。
3. **必须有地面**，而且覆盖整个路网，并位于 z = 0。没有地面就没有地面反射，停放在地下的车辆也可能被射线打到。
4. 简化模型：只保留对 5.89 GHz 传播有影响的结构，比如墙和屋顶；窗框、栏杆和树叶这类细节应删除。
5. 按材料拆分物体。一栋楼如果有砖墙和金属屋顶，就导出两个文件。上游场景也是这样拆分的。
6. 用 `File > Export > Stanford (.ply)` 导出到 `static/`，只勾选当前选中项，并设置为 Z 向上。

**文件名格式：** `<名字>-itu_<材料>.ply`，比如 `BuildingA-itu_brick.ply`。`make_scene.py` 根据文件名确定材料。

### 8.3 可用材料

下面这些材料在 5.89 GHz 有定义（来自 Sionna 内置的 ITU-R P.2040 表）：

| 用途 | 材料名 |
|---|---|
| 建筑 | `concrete`、`brick`、`marble`、`glass`、`metal` |
| 室内或轻质 | `plasterboard`、`wood`、`plywood`、`chipboard`、`ceiling_board` |
| 地面 | `very_dry_ground`、`medium_dry_ground`、`wet_ground`，道路也可以用 `concrete` |

`floorboard` 只定义在 50–100 GHz，不能用，`make_scene.py` 会拒绝它。

### 8.4 也可以用 mitsuba-blender 导出

如果你用 README 的方式直接导出 `scene.xml`，就不能使用 `make_scene.py`，需要自行保证：

- 材料名是 `itu_<材料>`，导出后 XML 里形如 `mat-itu_brick`。
- 每辆车都是一个单独的物体，名字是 `car_N`。
- 把 `scene.xml` 和 `meshes/` 放到 `my-project/sionna/`。

然后照常运行 `check_scene.py`。

### 8.5 车辆模板

要求：

- 单位是米，Z 轴朝上，车头朝 **+X**。车头朝别的方向时用 `--yaw` 旋转，比如车头朝 +Y 就用 `--yaw -90`。
- **面数越少越好。** 每辆车都有一个独立网格，每次移动都要更新。上游的车只有 12 个顶点，就是一个 4.4 × 1.8 × 1.5 m 的盒子。
- 建议用闭合的外壳，不需要内饰和玻璃细节。

`make_scene.py` 会读取路由文件，为每辆车生成 `car_N.ply`，把模板中心放到 z = −10 m 的地面以下，并统一使用 `metal` 材料。

不同车型按 `vType` 指定模板：

```bash
$PY make_scene.py my-project --default car.ply --type Truck=truck.ply --type Bus=bus.ply
```

**混合车型的限制：** `ALTITUDE` 和 `ANTENNA` 对所有车都一样。比如用轿车的高度配置时，卡车的车轮会陷到地下，天线也可能落在车身内部。如果需要精确到每种车型，就要修改服务端的 `antenna_displacement` 和位置处理代码。

### 8.6 定位细节

- SUMO 的车辆位置是**前保险杠**，而网格是以**中心**对齐的，所以模型整体比真实位置靠前约半个车长。上游就是这样，一般影响不大，但做近距离遮挡研究时要注意。
- 车辆移动超过 3 m（按单个坐标轴）或转向超过 90° 时，服务端才更新场景，两次更新之间车的朝向可能有偏差。这是上游默认值，改小会更精确，但更慢。

## 9. 第三步：生成、检查、运行

### 9.1 生成并检查

```bash
$PY make_scene.py my-project --default car.ply
```

```bash
$PY check_scene.py my-project --altitude 1.8 --antenna 1.05 --depth 3
```

退出码为 0 表示全部通过。任何一行出现 `FAIL` 都要先处理，再运行仿真。

| FAIL 内容 | 含义 | 处理方法 |
|---|---|---|
| `every veh<N> has a car_<N> mesh` | 缺少车辆网格 | 重新运行 `make_scene.py` |
| `car_N long axis on X` | 车头方向错误或尺寸异常 | 调整 `--yaw`，检查单位 |
| `net has a projection` | 路网没有投影 | 按 7.1 节修改 `<location>` |
| `road samples on the ground` | 场景和路网没对齐，或地面不完整 | 看输出里的 road 和 scene 坐标范围，按 8.1 节处理 |
| `road samples with open sky` | 道路上方有物体 | 检查是否对齐；隧道和高架有这个提示属于正常 |
| `wheels on the ground` | 车身悬空或陷入地下 | 令 `ANTENNA = ALTITUDE − 车高 / 2` |
| `SUMO angle 0` | 车头方向和 SUMO 角度不符 | 调整 `--yaw` |
| `antenna ... not inside` | 天线在车身内部 | 增大 `ALTITUDE`，并相应调整 `ANTENNA` |
| `ray tracing ... 0 paths` | 射线追踪没有路径 | 检查材料、法线和对齐 |

**这个检查不能保证的事：** 它只验证几何和配置是否一致，不能证明无线电结果符合真实世界。朝向检查只验证了车身的长轴方向，分不出车头和车尾，而对称的盒子模型也不受这个影响。

### 9.2 运行

```text
run_custom.sh <项目目录> <A|A2|B|C> <运行名> <仿真秒数> <种子> <最大交互次数> [时限秒数]
```

| 组别 | 含义 | 是否需要射线追踪 |
|---|---|---|
| `A` | 无共存，随机 LOS | 否 |
| `A2` | 有共存，随机 LOS | 否 |
| `B` | 有共存，Sionna 决定 LOS，3GPP 算功率 | 是 |
| `C` | 完整 VaN3Twin | 是 |

建议循序渐进：

先跑基线，确认车辆、PRR 和距离都正常：

```bash
bash run_custom.sh my-project A2 d3/A2-seed1 50 1 3
```

再跑短时间的射线追踪：

```bash
bash run_custom.sh my-project C test/C-seed1 10 1 3
```

确认没问题后，再跑完整时长：

```bash
bash run_custom.sh my-project C d3/C-seed1 50 1 3
```

可以用环境变量修改高度和卡死判定时间（秒）：

```bash
ALTITUDE=1.8 ANTENNA=1.05 STALL_LIMIT=300 bash run_custom.sh my-project C d3/C-seed1 50 1 3
```

**同一容器一次只能跑一个带射线追踪的实验**，因为服务端的端口是固定的。要并行就开多个容器。

### 9.3 看结果

运行名写成 `组名/组别-seed种子` 的形式，就能直接用 IV-B 的统计脚本：

```bash
$PY /workspace/ivb/analyze.py my-project/runs/d3
```

`runs/<运行名>/` 里的文件：

| 文件 | 内容 |
|---|---|
| `ns3.log` | 平均 PRR、时延、收发包数 |
| `rx.csv` | 每个收到的包：位置、距离、技术、LOS、SINR |
| `prr_*.csv` | 每个节点的 PRR 和时延 |
| `server-N.log` | 第 N 个服务端进程的日志；`ERROR: no car_N` 表示缺少车辆网格 |
| `restarts.txt` | 服务端重启记录，没有这个文件表示没有重启 |
| `DONE` | 成功完成的标记 |

**判断结果是否合理：**

1. `ns3.log` 的 PRR 不应为 0。
2. `rx.csv` 的 `distance` 应该在几十到几百米。如果达到几百万，就是路网缺投影。
3. `rx.csv` 的 `los` 列已按修正后的方法计算，可以用来判断链路是否被遮挡。用旧脚本跑出的结果不能这样用（见第 11 节）。
4. 只比较相同种子的逐包结果，不同种子的消息生成时间不同，无法逐包比较。

## 10. CARLA + OpenCDA 路线

这条路线要处理更多问题。下面是从 Town06 适配中已经确认的差异，脚本都在 `work/town06-sionna/`。

| 问题 | SUMO 路线 | CARLA 路线（Town06 已确认的做法） |
|---|---|---|
| 坐标 | 直接使用 | CARLA 是左手系，映射为 `(x, -y, z)`。检查脚本对 2769 个路点的覆盖率是 99.24%，不翻转 Y 时只有 268 个点落在路面上 |
| 朝向 | 服务端公式 | Sionna 偏航角取 `-yaw` |
| 车辆 ID | `veh1`… 连续 | Actor ID 不连续，比如 372，需要把 actor 动态分配到固定的 `car_N` 槽位 |
| 车辆高度 | `ALTITUDE` | 使用 CARLA 的 z，加上车身中心偏移（Town06 用 0.9 m） |
| 场景规模 | 通常很小 | Town06 导出后有 86793 个网格、约 1200 万个三角面，必须先合并静态网格 |

可以参考的脚本：

| 脚本 | 作用 |
|---|---|
| `prepare-rf-compute.py` | 清理导出的 PLY 中 Sionna 不需要的属性 |
| `merge-rf-static.py` | 合并静态网格 |
| `prepare-town06-dynamic-slots.py` | 添加可移动的车辆槽位 |
| `run-town06-sionna-dynamic.py` | 服务端适配：坐标转换和槽位分配 |

导入新地图时，还需要在 CARLA 一侧导入地图（`ImportAssets.sh` 和 OpenDRIVE 文件）、在 OpenCDA 配置里指定地图，并另外导出一份与 CARLA 几何一致的 Sionna 场景。这些步骤我没有在新地图上实测过，到时需要单独验证。

**Town06 的已知问题（迁移时不要带过去）：** 无线电结果没有校准，无路径时的值是 −277 dBm，同等条件下 Sionna 与 ns-3 差约 10.9 dB。详见 `VaN3Twin复现记录与组会汇报.md`。

## 11. 已知问题

### 服务端崩溃或卡死（根因未解决，已能自动恢复）

在 CPU 上长时间运行时，Sionna 服务端会随机出现下面两种情况：

- **崩溃：** `queue.cpp:356: remain == 1`（Dr.Jit 的线程池）。
- **卡死：** 进程还在，但不再回复。

第 IV-B 节 C 组（50 秒）的测试结果。四组同时运行，每个进程最多运行 90 分钟：

| 设置 | 结果 |
|---|---|
| 默认 20 线程 | 崩溃 2 次，第 3 次运行约 90 分钟未失败 |
| 8 线程 | 运行 90 分钟未失败后到时限，第 2 次运行约 19 分钟时崩溃 |
| 1 线程 | 约 18 分钟时卡死，第 2 次运行 90 分钟未失败 |
| 关闭 velocity | 约 90 分钟未失败，只测了一次，样本太少，不能算修复 |

所以限制线程数修不好这个问题。`run_custom.sh` 改用 `work/ivb/sionna_proxy.py`，它位于 ns-3 和服务端之间：服务端崩溃或超过 `STALL_LIMIT` 秒没有回复时，就启动新的服务端，重放所有车辆的最新位置，再重发未完成的请求。ns-3 不会察觉。同一个请求连续失败 5 次才放弃。

**代价：** 新服务端使用车辆的最新位置，而旧服务端可能还停留在最多差 3 m 的位置上（上游的更新阈值），所以重启前后的结果有微小差别。每次重启都记录在 `restarts.txt`，分析时可以检查。

### 上游的 LOS 判断错误

服务端用 `np.any(interaction_types == 0)` 判断 LOS（`sionna_v1_server_script.py:166`）。但 Sionna 用 0 表示 `NONE`，路径的交互次数不足最大值时，空余的位置也填 0。所以一条只反射一次的路径也会被判成 LOS。

用 `test_los.py` 在演示场景中实测，被建筑完全挡住的链路结果如下：

| 链路 | 上游判断 | 按第一个交互位判断（正确方法） |
|---|---|---|
| 无遮挡 | LOS | LOS |
| 穿过建筑 | **LOS（错误）** | NLOS |

正确的判断是看第一个位置：`interaction_types[0] == 0`。

影响范围：
- **B 组：** LOS 标记直接决定 3GPP 模型的结果，影响最大。
- **C 组：** 最终功率直接取 Sionna 的路径增益（`propagation-loss-model.cc:122`），不用 LOS 标记选择结果，所以影响很小。3GPP 模型仍会用 LOS 标记算一次 `power_ns3`，这可能改变随机数的消耗顺序，因此修正前后的逐包结果不一定完全相同。
- **`rx.csv` 的 `los` 列：** 未修正时 NLOS 比例被低估。例如第 IV-B 节未修正的 8 线程测试中，只有约 6% 的包标为 NLOS。

`run_custom.sh` 已默认修正（`VAN3TWIN_FIX_LOS=1`），`test_server_fix.py` 验证过修正后的结果。论文实验是否受此影响，我无法从公开材料确认。

### 上游的速度计算

ns-3 计算车速分量时，把角度（度）直接传给了 `cos` 和 `sin`（`traci-client.cc:386`），方向是错的。服务端没有读取 Doppler，所以目前不影响路径损耗和时延结果；如果要研究 Doppler，必须先修复。

### 上游默认高度

见第 3 节。`--altitude` 补丁的默认值仍是 1.5 m；`run_custom.sh` 和 `run_matrix_fixed.sh` 传入 1.8 m。

### 路径损耗的两个细节

- **求和方式：** 上游注释写的是非相干求和，代码实际是相干求和 `|Σa|²`，所以结果对单条路径很敏感。
- **采样数：** 上游默认每个发射端 1 万个采样。在演示场景 100 m 的无遮挡链路上，它漏掉了一条三次反射路径，路径损耗是 100.40 dB；用 Sionna 默认的 100 万采样时是 93.77 dB。工具目前保持上游设置。如果你的研究依赖单条链路的精确功率，建议对比不同采样数。

### 性能

在这台没有 NVIDIA GPU 的机器上，粗略估计如下：

| 因素 | 影响 |
|---|---|
| 车辆数 | 收发对数按平方增长，更新也更频繁，影响最大 |
| 最大交互次数 | 20 辆车时，单次射线追踪约为：1 次 0.6 s，3 次 1.2 s，5 次 2.0 s |
| 场景面数 | 有影响，但静态网格合并后影响较小 |

建议先用 10 秒的短时运行测速度，再决定完整实验的规模。想加速可以降低 `--max-depth`、`--samples-per-src`，或增大 `--position-threshold`。这些参数都会影响精度，修改后要和原设置对比。

## 12. 验证记录

演示项目：一栋 120 × 50 × 20 m 的建筑，一条 200 × 100 m 的环形路，4 辆车，发车间隔 10 s。

| 测试 | 结果 |
|---|---|
| `check_scene.py` 检查演示场景 | 12 项全部通过 |
| 路网整体平移 500 m（故意制造错误） | 正确报告 FAIL：道路落在地面上的比例为 0% |
| 路网不带投影（实际遇到的错误） | PRR 为 0，距离达数百万米；检查脚本现在会报告 FAIL |
| 上游的高度几何（`--altitude 3.0 --antenna 1.5`） | 正确报告 FAIL：车身最低点 z = 0.75 m |
| `test_server_fix.py` | 全部通过：路径损耗与独立计算一致，LOS 判断正确，`kill -9` 服务端后结果不变 |
| A2 组，60 秒 | 完成，用时约 3 秒；802.11p PRR 0.780，NR-V2X PRR 1.0 |
| C 组，60 秒（有投影） | 完成，用时约 86 秒，435 次射线追踪，没有重启；802.11p PRR 0.404，NR-V2X PRR 0.958 |

修正后的 C 组里，约 82% 的接收包标为 NLOS（修正前的同类运行全部标为 LOS），说明这个场景的建筑确实挡住了多数链路，LOS 修正也已生效。

演示场景的 PRR 只用来说明流程能跑通，不代表任何实验结论。这次 C 组没有发生崩溃，所以演示场景本身没有触发恢复流程；恢复功能是由 `test_server_fix.py` 单独验证的。

## 13. 文件清单

全部位于 `work/custom-scene/`：

| 文件 | 作用 |
|---|---|
| `make_demo.py` | 生成演示项目，也可以当作路网和路由的写法参考 |
| `make_scene.py` | 从静态网格和车辆模板生成 `scene.xml` |
| `check_scene.py` | 不运行 ns-3，检查场景、路网和车辆是否匹配 |
| `run_custom.sh` | 在不修改源码树的情况下运行自定义项目 |
| `patch_altitude.py` | 给示例程序增加 `--altitude` 参数 |
| `test_server_fix.py` | 通过 UDP 接口验证高度、LOS 修正和崩溃恢复 |
| `test_los.py` | 对比上游和正确的 LOS 判断 |
| `common.py` | 上面几个脚本的公共设置 |

崩溃恢复代理在 `work/ivb/sionna_proxy.py`。`work/ivb/sionna_server.py` 新增了这些环境变量（`run_custom.sh` 已全部设置好）。不设置时，行为与上游一致：

| 变量 | 作用 |
|---|---|
| `VAN3TWIN_SCENE` | 场景路径 |
| `VAN3TWIN_ANTENNA_Z` | 天线相对车辆中心的偏移 |
| `VAN3TWIN_DRJIT_THREADS` | Dr.Jit 线程数 |
| `VAN3TWIN_NO_VELOCITY` | 设为 1 时不设置车辆速度 |
| `VAN3TWIN_FIX_LOS` | 设为 1 时使用修正后的 LOS 判断 |
| `VAN3TWIN_NODE_Z_IS_ANTENNA` | 设为 1 时节点高度就是天线高度，车身中心放在它下方 `VAN3TWIN_ANTENNA_Z` 处 |
