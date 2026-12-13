import csv,json,hashlib
from pathlib import Path
import matplotlib
matplotlib.use('Agg')
import matplotlib.pyplot as plt
import numpy as np
H=Path(__file__).resolve().parent
out=H/'analysis';out.mkdir(exist_ok=True)
def read(run):return list(csv.DictReader((H/'runs'/run/'packets.csv').open()))
r=read('baseline-final');diag=read('repair-diagnostic')
def filt(e,rs=r):return [v for v in rs if v['event']==e]
tx=filt('WIFI_TX');rx=filt('WIFI_RX');done=filt('OBJECT_COMPLETE');conf=filt('COMPLETE_CONFIRMED')
assert len(tx)==len(rx)==2560 and len({v['seq'] for v in rx})==2560
assert len(done)==1 and len(conf)>0
assert len(filt('DIAGNOSTIC_DROP',diag))==1 and len(filt('OBJECT_COMPLETE',diag))==1
assert len([v for v in filt('WIFI_TX',diag) if v['seq']=='7'])==2
assert any(v['event']=='PC5_RX' and v['node']=='1' and v['chunk']=='0' and int(v['bitmap'])==0xffffff7f for v in diag)
assert any(v['event']=='WIRE_RX' and v['chunk']=='0' and int(v['bitmap'])==0xffffff7f for v in diag)
assert float(tx[0]['time_s'])>=min(float(v['time_s']) for v in filt('WIRE_RX'))
phy=list(csv.DictReader((H/'runs/baseline-final/wifi-phy.csv').open()))
assert all(v['bandwidth_mhz']=='80' and v['nss']=='1' and v['mode']=='HeMcs7' for v in phy if v['event']=='TX' and v['frame_type']=='DATA')
assert not any(v['frame_type']=='ACK' for v in phy if v['event']=='TX')
config=json.loads((H/'inputs/straight-24s/input-config.json').read_text())
original=json.loads((H/'wifi-config-change.json').read_text())['original_source_sha256']
assert all(hashlib.sha256((H.parent/'crossroad-reception'/n).read_bytes()).hexdigest()==sha for n,sha in original.items())
# Exact sampled node-position replay; radio-specific offsets remain in RT endpoints.
expected={(v['time_s'],v['node']):v for v in csv.DictReader((H/'inputs/straight-24s/mobility.csv').open())}
expected={(round(float(t),6),int(n)):v for (t,n),v in expected.items()}
err=0
for v in csv.DictReader((H/'runs/baseline-final/mobility-replayed.csv').open()):
 e=expected[(round(float(v['time_s']),6),int(v['node']))]
 err=max(err,max(abs(float(v[k])-float(e[k])) for k in ['x','y','z']))
first=float(tx[0]['time_s']);complete=float(done[0]['time_s']);nbytes=2560*2176
lat=np.array([float(v['latency_ms']) for v in rx])
metrics=dict(unique_frames=len(rx),synthetic_object_bytes=nbytes,first_data_s=first,complete_s=complete,rsu_confirmed_s=float(conf[0]['time_s']),transfer_seconds=complete-first,transfer_goodput_mbps=nbytes*8/(complete-first)/1e6,window_goodput_mbps=nbytes*8/(22.5-3.1)/1e6,handovers=len(filt('HANDOVER')),per_wifi_frames={f'wifi{n-1}':sum(v['src']==str(n) for v in rx) for n in range(2,7)},delivered_packet_latency_ms=dict(mean=float(lat.mean()),p95=float(np.percentile(lat,95))),replay_coordinate_max_error_m=err,alignment=config['alignment'],repair_diagnostic=dict(injected_drops=1,seq7_tx_count=2,pc5_bitmap_and_wired_repair_verified=True,completed=True),original_source_hashes_unchanged=True,monitor_device_calibration=False)
(out/'metrics.json').write_text(json.dumps(metrics,indent=2))
fig,axes=plt.subplots(3,1,figsize=(12,9),sharex=True)
t=np.array([float(v['time_s']) for v in rx]);axes[0].plot(t,np.arange(1,len(t)+1)*2176/1024**2);axes[0].set_ylabel('Unique received (MiB)');axes[0].axvline(complete,color='green',ls='--');axes[0].set_title('Straight road: PC5-controlled WiFi transfer (functional baseline)')
axes[1].scatter([float(v['time_s']) for v in tx],[int(v['src'])-1 for v in tx],s=3);axes[1].set_ylabel('Sending WiFi node');axes[1].set_yticks(range(1,6))
bins=np.arange(3,24);hist,_=np.histogram(t,bins);axes[2].bar(bins[:-1]+.5,hist*2176*8/1e6,width=.85);axes[2].set_ylabel('Goodput (Mbps / 1s)');axes[2].set_xlabel('Simulation time (s)')
for ax in axes:ax.grid(alpha=.2);ax.set_xlim(3,23)
fig.tight_layout();fig.savefig(out/'transfer-results.png',dpi=140);fig.savefig(out/'transfer-results.svg')
report=f'''# 直路联合仿真：首轮功能验证

本轮采用用户指定的 PC5 控制与反馈、WiFi 传输数据方案。原十字路口工程与环境保持不变。这是业务闭环功能基线，不是完成实机校准的 Monitor 注入系统。

## 场景与对齐

道路长 120 m、宽 7 m；一辆车以 5 m/s 向东行驶。5 个 WiFi 节点位于 x=0、15、30、45、60 m，PC5 RSU 位于 x=-4 m。路边天线高度 5 m，车载天线高度 1.8 m，WiFi 与 PC5 端点相对车体中心前后各偏移 0.7 m。杆基位置与天线参考位置不同：天线朝道路侧偏移 0.35 m。

SUMO 位置是车头中心，Sionna 车体中心向后移半个车长（2.5 m）。检查所有 230 个车辆在场快照，车体没有越出车道，中心坐标误差最大 {config['alignment']['max_body_coordinate_error_m']:.3g} m。ns-3 回放坐标误差最大 {err:.3g} m。采样间使用零阶保持，不计算连续多普勒。车辆在 23 s 后驶离，仿真在 24 s 结束。

![SUMO 路网与轨迹](../straight-road-scene/figures/sumo-layout.png)

![Sionna 三维场景](../straight-road-scene/figures/sionna-scene.png)

## 联合仿真与通信路径

1. SUMO 独立运行，将轨迹写入 FCD XML；本轮不使用实时 TraCI/socket 联动。
2. Python 读取 XML，将车体位置与两个天线端点放入 Sionna。0～24 s 每 0.1 s 一次，共 241 个信道时刻；30 条有向 WiFi 链路和 2 条 PC5 链路，共 7712 行。车离场后车载链路标记无效。WiFi 与 PC5 分频计算，保留直射与最多三阶镜面反射；65 个频点计算带宽平均功率增益。
3. ns-3 读取 mobility.csv 和 channels.csv，按模拟时间使用最近过去样本。Sionna 到 ns-3 是 CSV 文件回放，无 UDP/TCP socket；网络拥塞仍由 ns-3 计算，网络反馈不改变 SUMO 速度。
4. PC5 使用 UDP 组播承载信标和反馈；两端是侧链 UE，无 gNB。RSU 到各 WiFi 节点采用独立 1 Gbps、1 ms 点到点链路和 UDP 指令，指令实际经历网络传输。
5. WiFi 使用 PacketSocket + AdhocWifiMac 广播，802.11ax HE、80 MHz、主信道64（整个80 MHz信道中心5290 MHz）、NSS1、MCS7、GI800ns、20dBm；无 MAC ACK、无聚合。2176 字节业务载荷另加32字节业务头，发送间隔250us是本轮配置假设，不是实测驱动时延。PC5沿用5890 MHz、10 MHz、23dBm、Mode2随机选择、每消息最多5次发送，真实设备制式和射频参数仍待确认。两种无线信道之间不计算跨制式干扰。

## 本轮业务

WiFi节点从3 s开始每100 ms发送探测广播。车辆只有实际解码探测帧后才将该节点视为候选，最近350 ms内有效且RSSI高于-85dBm；以3dB滞回选择发送方。阈值和策略是功能基线假设，尚未实测校准。没有按固定地理半径强制制造通信区间或预设节点切换时间。

RSU从3.11 s开始每200 ms发PC5信标，车辆从3.21 s开始每200 ms发反馈，两方向应用发送错开100 ms，以避开旧NR库已知收发边界问题。本轮不验证高并发或系统容量。

对象包含2560个2176字节的模拟数据帧，共 {nbytes} 字节（{nbytes/1024**2:.4f} MiB），各WiFi节点预置同一对象，不计文件预分发耗时。每块32帧。车辆通过PC5发送所选节点、当前块号、32位接收位图；RSU通过有线UDP下发缺失帧集合。WiFi只在收到指令后发送。切换时RSU给旧节点停止指令、给新节点续传指令，车辆保留已有帧并去重。全部收齐后车辆继续发送完成通知，RSU停止数据任务。没有FEC，本轮是选择性重传；对象为模拟载荷，不包含真实文件内容校验。

## 结果

- 正常运行：发送2560帧，唯一接收2560帧；5个WiFi节点都参与发送。
- 首帧发送：{first:.6f} s；车辆完成：{complete:.6f} s；RSU首次收到完成反馈：{metrics['rsu_confirmed_s']:.6f} s。
- 从首帧发送到完成的有效吞吐量：{metrics['transfer_goodput_mbps']:.3f} Mbps；固定业务统计窗口[3.1,22.5) s为{metrics['window_goodput_mbps']:.3f} Mbps。
- 切换 {metrics['handovers']} 次，包含往返切换。简单RSSI决策对多径波动敏感，尚未优化，不等同于顺序且无缝的5节点接续。
- 成功数据帧发送调用到接收回调平均时延 {lat.mean():.4f} ms，P95 {np.percentile(lat,95):.4f} ms。未计入真实主机、驱动、FEC处理时延，不能作为实机端到端时延。
- 独立补传诊断：仅在接收应用处丢弃序号7一次；确认缺包位图经过PC5到RSU、再经有线UDP到WiFi；序号7发送两次，最终对象完整。该人为丢弃仅验证补传逻辑，不是自然无线丢包统计。

![累计接收量、发送节点与逐秒吞吐量](analysis/transfer-results.png)

上图第一部分显示对象累计交付进度；第二部分显示实际发送节点及往返切换；第三部分显示每秒唯一业务字节的吞吐量。块间等待PC5反馈是当前低吞吐的重要原因。不能将这轮约几Mbps直接拿来对比实机峰值约70Mbps。

## 已验证与限制

编译复用95个原库，构建检查确认受保护文件未变；原十字路口源文件哈希也未变。验证了HE发送向量、无MAC ACK、节点坐标回放、数据仅在有线指令后发送、完成反馈和补传诊断。

本轮只具备Monitor系统部分可观测行为的抽象：免关联、无逐帧ACK、应用反馈补传、固定速率与发送节奏。AX210注入驱动、接收过滤细节、有限驱动队列、操作系统调度和时延分布尚未复刻或校准。只有一条轨迹和一组网络随机运行，不提供真实道路性能置信区间。

## 文件与运行

本目录 prepare_inputs.py 生成轨迹/信道，radio-topology.h 配置双无线及有线网络，replay-channel.h 将Sionna增益与时延接入ns-3，crossroad-reception.cc 实现业务状态机，build.py 编译，run.py 执行，analyze_straight.py 生成检查结果和本报告。

从宿主机运行（输出目录必须不存在）：

```bash
podman exec van3twin-crossroad-isolated /usr/bin/python3 -B /workspace/straight-road-reception/build.py
podman exec van3twin-crossroad-isolated /usr/bin/python3 -B /workspace/straight-road-reception/run.py --input /workspace/straight-road-reception/inputs/straight-24s --output /workspace/straight-road-reception/runs/manual-new --app-stop 22.5 --sim-stop 24 --run 1
```

正常结果在 runs/baseline-final；补传诊断在 runs/repair-diagnostic；详细汇总在 analysis/metrics.json。诊断参数为 --diagnostic-drop-seq 7，正常运行保持默认-1。
'''
(H/'直路联合仿真_首轮结果.md').write_text(report)
print(json.dumps(metrics,indent=2))
