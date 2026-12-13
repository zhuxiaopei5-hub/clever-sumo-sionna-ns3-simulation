#!/usr/bin/env python3
"""Render the recorded PC5 feedback, WiFi repair, and mobile file delivery as a GIF."""

import argparse
import bisect
import csv
import hashlib
import json
import math
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont


PROJECT = Path(__file__).resolve().parents[2]
WORK = Path(__file__).resolve().parent
OUTPUT = PROJECT / "reports/straight-road-monitor/outputs"
INPUT = PROJECT / "workspace/straight-road-reception/inputs/straight-24s"
REPAIR = PROJECT / "workspace/straight-road-monitor-v2/validated/repair-check"
MOBILE = PROJECT / "workspace/straight-road-handover-comparison/results/run-1/dynamic"
SIZE = (1920, 1080)
FRAME_MS = 120

COLORS = {
    "background": "#F2F5F9",
    "paper": "#FFFFFF",
    "navy": "#173A60",
    "ink": "#203C58",
    "muted": "#697D94",
    "border": "#D7E1EC",
    "wifi": "#A00049",
    "wifi_pale": "#F8EAF1",
    "pc5": "#00877D",
    "pc5_pale": "#E4F4EF",
    "repair": "#BB700D",
    "repair_pale": "#FFF1DB",
    "loss": "#C23B48",
    "road": "#DDE4EB",
    "grass": "#EAF1ED",
    "inactive": "#A8B8C8",
}


@lru_cache(maxsize=None)
def font(size, bold=False):
    weight = "Bold" if bold else "Regular"
    path = f"/usr/share/fonts/opentype/noto/NotoSansCJK-{weight}.ttc"
    return ImageFont.truetype(path, size, index=2)


def text(draw, x, y, value, size=22, color=None, bold=False, anchor="lt"):
    draw.text((x, y), str(value), font=font(size, bold), fill=color or COLORS["ink"], anchor=anchor)


def centered(draw, box, value, size=22, color=None, bold=False):
    x1, y1, x2, y2 = box
    text(draw, (x1 + x2) / 2, (y1 + y2) / 2, value, size, color, bold, "mm")


def card(draw, box, fill=None, outline=None, radius=20, width=2):
    draw.rounded_rectangle(box, radius, fill=fill or COLORS["paper"], outline=outline or COLORS["border"], width=width)


def dashed(draw, points, color, width=2, dash=8, gap=7):
    for start, end in zip(points, points[1:]):
        dx, dy = end[0] - start[0], end[1] - start[1]
        length = math.hypot(dx, dy)
        for at in range(0, math.ceil(length), dash + gap):
            stop = min(at + dash, length)
            a = (start[0] + dx * at / length, start[1] + dy * at / length)
            b = (start[0] + dx * stop / length, start[1] + dy * stop / length)
            draw.line([a, b], fill=color, width=width)


def arrow(draw, start, end, color, width=3, dash=False, pulse=None):
    if dash:
        dashed(draw, [start, end], color, width)
    else:
        draw.line([start, end], fill=color, width=width)
    angle = math.atan2(end[1] - start[1], end[0] - start[0])
    length = 12 if width < 5 else 15
    sides = [end]
    for offset in (-0.46, 0.46):
        sides.append((end[0] - length * math.cos(angle + offset), end[1] - length * math.sin(angle + offset)))
    draw.polygon(sides, fill=color)
    if pulse is not None:
        u = pulse % 1
        cx, cy = (start[i] + (end[i] - start[i]) * u for i in (0, 1))
        draw.ellipse((cx - 7, cy - 7, cx + 7, cy + 7), fill=color, outline=COLORS["paper"], width=2)


def world_x(value):
    return 76 + (value + 30) * 6.8


class Replay:
    def __init__(self, folder):
        self.folder = folder
        self.summary = json.loads((folder / "run-summary.json").read_text())
        self.total = self.summary["counts"]["object_frames"]
        self.first_time = [None] * self.total
        self.progress_times = [3.1]
        self.progress_values = [0]
        self.recovered_times = []
        self.switches = []
        self.grants = []
        self.feedback = []
        self.repair_tx = []
        self.repairs_received = []
        self.complete = None
        self.drop_time = None
        self.beacon_time = None
        self.first_frame_time = None
        active = None
        count = 0
        known = bytearray(self.total)
        awaiting_repair = set()
        with (folder / "packets.csv").open() as source:
            for row in csv.DictReader(source):
                event = row["event"]
                time = float(row["time_s"])
                seq = int(row["seq"])
                src, dst = int(row["src"]), int(row["dst"])
                kind = int(row["kind"])
                target = int(row["target"])
                if event == "PC5_RX" and kind == 2 and self.beacon_time is None:
                    self.beacon_time = time
                if event == "PC5_TX" and kind == 3:
                    self.feedback.append((time, int(row["chunk"]) * 32, int(row["bitmap"]), target))
                if event == "WIRE_RX" and target == dst and 2 <= dst <= 6:
                    self.grants.append((time, dst, kind))
                    active = dst
                if event == "HANDOVER":
                    self.switches.append((time, active, target))
                if event == "DIAGNOSTIC_DROP":
                    self.drop_time = time
                if event == "WIFI_TX" and int(row["bitmap"]) == 1:
                    self.repair_tx.append((time, seq, src))
                    awaiting_repair.add(seq)
                if event == "WIFI_RX":
                    assert not known[seq], "Fresh reception must have a new object sequence"
                    known[seq] = 1
                    self.first_time[seq] = time
                    count += 1
                    self.progress_times.append(time)
                    self.progress_values.append(count)
                    if self.first_frame_time is None:
                        self.first_frame_time = time
                    if seq in awaiting_repair:
                        self.repairs_received.append((time, seq, src))
                        awaiting_repair.remove(seq)
                if event == "DECODE_START":
                    # The existing model fills FEC-restored source sequences just
                    # before it logs DECODE_START. Reconstruct those exact counts.
                    base = int(row["chunk"])
                    restored = 0
                    for index in range(base, min(self.total, base + 600)):
                        if not known[index]:
                            assert kind == 6, "Only parity-triggered decoding can fill a missing source frame"
                            known[index] = 1
                            self.first_time[index] = time
                            restored += 1
                    if restored:
                        count += restored
                        self.recovered_times.extend([time] * restored)
                        self.progress_times.append(time)
                        self.progress_values.append(count)
                if event == "OBJECT_COMPLETE":
                    self.complete = time
        assert count == self.summary["counts"]["unique_frames"]
        assert len(self.recovered_times) == self.summary["counts"].get("fec_recovered", 0)
        assert len(self.switches) == self.summary["counts"].get("HANDOVER", 0)
        self.grant_times = [item[0] for item in self.grants]
        self.switch_times = [item[0] for item in self.switches]
        self.feedback_times = [item[0] for item in self.feedback]

    def count(self, time):
        index = bisect.bisect_right(self.progress_times, time) - 1
        return self.progress_values[index] if index >= 0 else 0

    def active(self, time):
        index = bisect.bisect_right(self.grant_times, time) - 1
        return self.grants[index][1] if index >= 0 else None

    def switch_count(self, time):
        return bisect.bisect_right(self.switch_times, time)

    def rate(self, time):
        return (self.count(time) - self.count(time - 0.5)) * 2176 * 8 / 0.5 / 1e6


@dataclass
class Segment:
    chapter: int
    phase: str
    seconds: float
    start: float
    end: float


def frame_plan(repair, mobile):
    repair_rx = next(time for time, seq, _ in repair.repairs_received if seq == 7)
    settled_time = max(22.5, mobile.progress_times[-1])
    segments = [
        Segment(0, "beacon", 1.68, 3.11, repair.beacon_time),
        Segment(0, "ready", 1.68, 3.16, 3.164832178),
        Segment(0, "grant", 1.44, 3.164832178, 3.165832674),
        Segment(0, "data", 1.44, 3.168833245, 3.1704),
        Segment(0, "gap", 1.92, repair.drop_time, 3.5599),
        Segment(0, "report", 1.68, 3.56, 3.564832173),
        Segment(0, "repair_grant", 1.44, 3.564832173, 3.565832669),
        Segment(0, "repair", 1.92, repair.repair_tx[0][0], repair_rx + 0.002),
        Segment(0, "switch", 1.92, repair.switches[0][0], repair.switches[0][0] + 0.012),
        Segment(0, "continue", 1.68, repair.switches[0][0] + 0.012, repair.complete),
        Segment(0, "complete", 1.44, repair.complete, 4.46484),
        Segment(1, "mobile", 16.80, 3.1, 22.5),
        Segment(1, "deadline", 2.40, settled_time, settled_time),
    ]
    plan = []
    for segment in segments:
        frames = round(segment.seconds * 1000 / FRAME_MS)
        for index in range(frames):
            fraction = index / max(1, frames - 1)
            plan.append({
                "chapter": segment.chapter,
                "phase": segment.phase,
                "time": segment.start + (segment.end - segment.start) * fraction,
                "duration_ms": FRAME_MS,
            })
    return plan


def draw_car(draw, cx, cy, clock):
    draw.ellipse((cx - 56, cy + 23, cx + 56, cy + 35), fill="#C1CED8")
    draw.rounded_rectangle((cx - 49, cy - 25, cx + 49, cy + 25), 16, fill=COLORS["wifi"], outline=COLORS["paper"], width=3)
    for xx in (cx - 28, cx + 27):
        for yy in (cy - 29, cy + 23):
            draw.rounded_rectangle((xx - 10, yy, xx + 10, yy + 6), 3, fill=COLORS["navy"])
    draw.polygon([(cx - 18, cy - 18), (cx + 21, cy - 18), (cx + 29, cy + 18), (cx - 22, cy + 18)], fill="#E2EDF5")
    draw.line([(cx + 23, cy - 17), (cx + 29, cy + 17)], fill=COLORS["navy"], width=2)
    draw.ellipse((cx - 16, cy - 11, cx - 4, cy + 1), fill=COLORS["pc5"], outline=COLORS["paper"], width=2)
    draw.ellipse((cx + 4, cy - 11, cx + 16, cy + 1), fill=COLORS["wifi"], outline=COLORS["paper"], width=2)
    pulse = 7 + 6 * (clock % 1)
    draw.arc((cx - 10 - pulse, cy - 5 - pulse, cx - 10 + pulse, cy - 5 + pulse), 190, 350, fill=COLORS["pc5"], width=2)


def draw_scene(draw, replay, state, index):
    time, chapter, phase = state["time"], state["chapter"], state["phase"]
    active = replay.active(time)
    card(draw, (28, 134, 954, 1028))
    text(draw, 54, 153, "直路移动场景与文件接收", 28, bold=True)
    text(draw, 54, 195, "WiFi 节点间距 15 m · 车速 18 km/h · 同车 OBU / WiFi 双接口", 20, COLORS["muted"])
    chapter_title = "片段 1 / 2　缺帧补传诊断 · 关键事件慢放" if chapter == 0 else "片段 2 / 2　长文件移动传输 · 按日志回放"
    card(draw, (54, 234, 928, 277), COLORS["pc5_pale"] if chapter == 0 else "#EAF0F7", radius=10, width=0)
    text(draw, 70, 244, chapter_title, 22, COLORS["pc5"] if chapter == 0 else COLORS["navy"], True)

    draw.rounded_rectangle((54, 291, 928, 715), 14, fill=COLORS["grass"])
    draw.rectangle((54, 480, 928, 499), fill="#C6D1DA")
    draw.rectangle((54, 499, 928, 646), fill=COLORS["road"])
    draw.rectangle((54, 646, 928, 664), fill="#C6D1DA")
    for x in range(65, 915, 60):
        draw.line([(x, 571), (x + 32, 571)], fill=COLORS["paper"], width=4)
    for yy, reverse in ((534, True), (612, False)):
        for xx in (125, 475, 825):
            start = (xx + 25, yy) if reverse else (xx - 25, yy)
            end = (xx - 25, yy) if reverse else (xx + 25, yy)
            arrow(draw, start, end, "#B0BECC", 2)

    rsu = (world_x(-4), 330)
    bus_y = 311
    draw.line([(rsu[0], rsu[1] - 16), (rsu[0], bus_y), (world_x(60), bus_y)], fill=COLORS["navy"], width=3)
    text(draw, 470, 293, "RSU → WiFi 节点有线控制网", 18, COLORS["navy"], anchor="mm")
    for device in range(2, 7):
        xx = world_x((device - 2) * 15)
        draw.line([(xx, bus_y), (xx, 395)], fill=COLORS["navy"], width=2)
        draw.line([(xx, 393), (xx, 480)], fill="#8E9DAA", width=7)
        draw.ellipse((xx - 18, 473, xx + 18, 485), fill="#B7C4CB")
        color = COLORS["wifi"] if device == active else COLORS["navy"]
        if device == active:
            draw.ellipse((xx - 30, 400, xx + 30, 459), fill=COLORS["wifi_pale"], outline=COLORS["wifi"], width=2)
        draw.rounded_rectangle((xx - 19, 414, xx + 19, 445), 6, fill=COLORS["paper"], outline=color, width=3)
        for dx in (-10, 10):
            draw.line([(xx + dx, 416), (xx + dx, 397)], fill=color, width=3)
        for radius in (27, 35):
            draw.arc((xx - radius, 420 - radius, xx + radius, 420 + radius), 210, 330, fill=color, width=2)
        centered(draw, (xx - 45, 349, xx + 45, 379), f"WiFi {device - 1}", 21, color, True)
    draw.line([(rsu[0], 342), (rsu[0], 480)], fill="#8E9DAA", width=7)
    card(draw, (rsu[0] - 22, rsu[1] - 17, rsu[0] + 22, rsu[1] + 17), COLORS["paper"], COLORS["pc5"], 5, 3)
    draw.line([(rsu[0] - 12, rsu[1] - 17), (rsu[0] - 12, rsu[1] - 34)], fill=COLORS["pc5"], width=3)
    card(draw, (88, 323, 223, 362), COLORS["paper"], radius=6, width=0)
    centered(draw, (88, 323, 223, 362), "RSU / PC5", 22, COLORS["pc5"], True)
    draw.line([(223, 342), (rsu[0] - 26, rsu[1])], fill=COLORS["pc5"], width=2)

    pose_index = bisect.bisect_right(POSE_TIMES, time) - 1
    position = POSES[pose_index]
    cx, cy = world_x(position), 611
    pc5_start, pc5_end = rsu, (cx - 10, cy - 27)
    data_color = COLORS["repair"] if phase == "repair" else COLORS["wifi"]
    if time >= 3.11:
        if phase in ("ready", "report"):
            pc5_start, pc5_end = pc5_end, pc5_start
        arrow(draw, pc5_start, pc5_end, COLORS["pc5"], 3, dash=True, pulse=index / 9)
    if active is not None:
        start = (world_x((active - 2) * 15), 446)
        arrow(draw, start, (cx + 10, cy - 27), data_color, 5, pulse=index / 7)
        if phase in ("grant", "repair_grant", "switch", "mobile"):
            draw.ellipse((start[0] - 7, bus_y - 7, start[0] + 7, bus_y + 7), fill=COLORS["navy"])
    draw_car(draw, cx, cy, index / 8)
    label_x = min(cx, 842)
    centered(draw, (label_x - 80, 654, label_x + 80, 680), "车辆 OBU + WiFi", 19, COLORS["navy"], True)

    for tick in range(-30, 91, 15):
        xx = world_x(tick)
        draw.line([(xx, 687), (xx, 694)], fill=COLORS["muted"], width=1)
        text(draw, xx, 699, str(tick), 17, COLORS["muted"], anchor="mt")
    text(draw, 909, 681, "x / m", 17, COLORS["muted"], anchor="rt")

    text(draw, 62, 743, "车端接收位图 · 每格代表 1 个源帧", 22, bold=True)
    if chapter == 0:
        base = 0
        bits = [replay.first_time[i] is not None and replay.first_time[i] <= time for i in range(32)]
    else:
        feedback_index = bisect.bisect_right(replay.feedback_times, time) - 1
        if feedback_index >= 0:
            _, base, mask, _ = replay.feedback[feedback_index]
            bits = [bool(mask & (1 << bit)) for bit in range(32)]
        else:
            base, bits = 0, [False] * 32
    for bit, filled in enumerate(bits):
        x = 64 + (bit % 8) * 45
        y = 785 + (bit // 8) * 27
        missing = chapter == 0 and bit == 7 and replay.drop_time <= time and not filled
        fill = COLORS["loss"] if missing else COLORS["pc5"] if filled else "#DCE4ED"
        draw.rounded_rectangle((x, y, x + 38, y + 22), 4, fill=fill)
        centered(draw, (x, y, x + 38, y + 22), str(bit), 16, COLORS["paper"] if filled or missing else COLORS["muted"])
    text(draw, 64, 899, f"序号范围 {base:,}～{base + 31:,}", 18, COLORS["muted"])
    if chapter == 0:
        restored = replay.first_time[7] is not None and replay.first_time[7] <= time
        if time < replay.drop_time:
            caption, value, color = "诊断设置", "主动丢弃源帧 7", COLORS["navy"]
        elif not restored:
            caption, value, color = "位图中的缺口", "等待补回源帧 7", COLORS["loss"]
        else:
            caption, value, color = "缺口已补齐", "源帧 7 已到车端", COLORS["pc5"]
        text(draw, 466, 787, caption, 20, COLORS["muted"])
        text(draw, 466, 823, value, 26, color, True)
        text(draw, 466, 870, "关闭 FEC，检验 PC5 反馈与 WiFi 补传", 19, COLORS["muted"])
    else:
        text(draw, 466, 787, "切换后延续同一文件的接收记录", 23, bold=True)
        text(draw, 466, 827, f"已收齐 / 恢复 {replay.count(time):,} 个源帧", 24, COLORS["wifi"], True)
        text(draw, 466, 870, "位图随 PC5 反馈送达 RSU", 20, COLORS["muted"])

    progress = replay.count(time) / replay.total
    draw.rounded_rectangle((55, 929, 927, 937), 4, fill="#DEE5EE")
    if progress > 0:
        draw.rounded_rectangle((55, 929, 55 + 872 * progress, 937), 4, fill=COLORS["wifi"])
    card(draw, (54, 949, 928, 992), COLORS["navy"], radius=10, width=0)
    text(draw, 73, 960, f"t = {time:.3f} s", 23, COLORS["paper"], True)
    sender = f"当前授权 WiFi {active - 1}" if active else "等待首次授权"
    text(draw, 360, 960, sender, 22, COLORS["paper"], True)
    text(draw, 906, 960, f"文件进度 {progress * 100:.2f}%", 22, COLORS["paper"], True, "rt")
    for xx, color, label in ((66, "wifi", "WiFi 数据"), (290, "pc5", "PC5 信标 / 反馈"), (568, "navy", "有线控制"), (780, "repair", "补传")):
        draw.ellipse((xx, 1006, xx + 10, 1016), fill=COLORS[color])
        text(draw, xx + 19, 1001, label, 18, COLORS["navy"])


PHASE_COPY = {
    "beacon": ("RSU 持续发送 PC5 信标", "车辆 OBU 听到路侧 RSU，建立可用的控制联系。", 0),
    "ready": ("OBU 通过 PC5 上报就绪与选点", "车辆已收到 WiFi 探测帧，向 RSU 报告选择 WiFi 1。", 1),
    "grant": ("RSU 经有线链路授权 WiFi 1", "WiFi 节点收到源帧范围，准备向车载 WiFi 接口广播。", 2),
    "data": ("WiFi 1 向车辆传送文件源帧", "车辆按文件序号登记每个成功收到的源帧。", 3),
    "gap": ("车端出现源帧 7 的接收缺口", "诊断主动丢弃源帧 7，其余帧继续接收并记录。", 3),
    "report": ("OBU 把缺口位图反馈给 RSU", "32 帧位图中第 7 位为空，RSU 据此定位待补源帧。", 1),
    "repair_grant": ("RSU 通知 WiFi 1 补传源帧 7", "补传指令经有线网络到达对应 WiFi 节点。", 2),
    "repair": ("WiFi 1 补回缺失的源帧 7", "补传沿 WiFi 数据面到达车辆，接收位图补齐这一格。", 3),
    "switch": ("RSU 将发送节点切到 WiFi 2", "旧节点收到停止指令，新节点接续已授权的文件序号。", 2),
    "continue": ("按原文件序号继续接收与补全", "接收记录跨节点保留，后续缺口继续反馈与修复。", 3),
    "complete": ("车辆完成文件交付并回报 RSU", "本段 2,560 个源帧收齐，所需解码完成后确认交付。", 1),
    "deadline": ("业务窗口结束，保留实际交付进度", "本段长文件交付 88.70%，22 次授权切换来自日志。", 3),
}


def draw_flow(draw, replay, state, index):
    time, phase = state["time"], state["phase"]
    active = replay.active(time)
    switches = replay.switch_count(time)
    previous = None
    if switches:
        _, previous, new = replay.switches[switches - 1]
    else:
        new = active or 2
    if phase == "switch":
        previous, new = 2, 3
    left_wifi = previous or active or 2
    right_wifi = new if previous else (3 if left_wifi == 2 else 2)
    headline, subtitle, emphasis = PHASE_COPY.get(phase, ("WiFi 数据下行与 PC5 状态反馈持续进行", "车辆沿直路前进，RSU 随反馈更新发送节点。", 3))
    if phase == "mobile" and switches and time - replay.switches[switches - 1][0] < 0.25:
        headline = f"RSU 授权切换　WiFi {previous - 1} → WiFi {new - 1}"
        subtitle, emphasis = "新节点延续文件序号，车端保留已接收帧和缺口记录。", 2
    elif phase == "mobile" and active:
        headline = f"WiFi {active - 1} 传文件，OBU 持续回报接收状态"
    card(draw, (978, 134, 1892, 590))
    text(draw, 1003, 152, "OBU、RSU 与 WiFi 节点的业务路径", 27, bold=True)
    text(draw, 1004, 202, headline, 27, COLORS["repair"] if phase in ("report", "repair_grant", "repair") else COLORS["wifi"], True)
    text(draw, 1004, 247, subtitle, 21, COLORS["muted"])

    xs = [1075, 1318, 1556, 1792]
    labels = ["车辆 OBU / WiFi", "路侧 RSU", f"WiFi {left_wifi - 1}", f"WiFi {right_wifi - 1}"]
    for x, label in zip(xs, labels):
        card(draw, (x - 91, 297, x + 91, 340), "#EBF0F6", radius=8, width=0)
        centered(draw, (x - 91, 297, x + 91, 340), label, 20, COLORS["navy"], True)
        dashed(draw, [(x, 347), (x, 566)], COLORS["border"], 2, 5, 7)

    pc5_label = "PC5　就绪 / 选点 / 接收位图"
    if phase == "report":
        pc5_label = "PC5　缺口位图：源帧 7 待补"
    elif phase == "complete":
        pc5_label = "PC5　文件完成反馈"
    wired_label = "有线 UDP　源帧范围授权"
    if phase == "repair_grant":
        wired_label = "有线 UDP　补传源帧 7"
    elif phase == "switch" or (phase == "mobile" and emphasis == 2):
        wired_label = "有线 UDP　停止旧节点 / 授权新节点"
    data_label = "WiFi　广播源帧 / 冗余帧"
    if state["chapter"] == 0:
        data_label = "WiFi　文件源帧广播"
    if phase == "repair":
        data_label = "WiFi　选择性补传源帧 7"
    if phase == "continue":
        data_label = "WiFi　同一文件继续传送"
    active_column = 3 if active == right_wifi else 2
    rows = [
        (1, 0, "PC5　周期信标", COLORS["pc5"]),
        (0, 1, pc5_label, COLORS["pc5"]),
        (1, active_column, wired_label, COLORS["navy"]),
        (active_column, 0, data_label, COLORS["repair"] if phase == "repair" else COLORS["wifi"]),
    ]
    switching = phase == "switch" or (phase == "mobile" and emphasis == 2)
    if switching:
        rows[2:3] = [
            (1, 2, f"有线 UDP　停止 WiFi {left_wifi - 1}", COLORS["navy"]),
            (1, 3, f"有线 UDP　授权 WiFi {right_wifi - 1}", COLORS["navy"]),
        ]
    for row, (source, dest, label, color) in enumerate(rows):
        y = (371 + row * 45) if switching else (379 + row * 55)
        highlighted = row in (2, 3) if switching else row == emphasis
        color = color if highlighted else "#899BAF"
        label_x = (xs[source] + xs[dest]) / 2
        text(draw, label_x, y - 13, label, 19, color, highlighted, "mb")
        start = (xs[source] + (10 if dest > source else -10), y)
        end = (xs[dest] - (10 if dest > source else -10), y)
        arrow(draw, start, end, color, 4 if highlighted else 2, pulse=index / 8 if highlighted else None)


def draw_chart(draw, replay, state):
    time = state["time"]
    end_time = 4.5 if state["chapter"] == 0 else 22.5
    card(draw, (978, 608, 1892, 878))
    text(draw, 1004, 625, "车辆文件有效接收速率 / Mbps", 26, bold=True)
    text(draw, 1864, 633, "0.5 s 滑动窗口", 20, COLORS["muted"], anchor="rt")
    x1, x2, y1, y2 = 1060, 1861, 693, 824

    def point(t, value):
        return (x1 + (t - 3.1) / (end_time - 3.1) * (x2 - x1), y2 - min(80, value) / 80 * (y2 - y1))

    for tick in range(0, 81, 20):
        yy = point(3.1, tick)[1]
        draw.line([(x1, yy), (x2, yy)], fill=COLORS["border"], width=1)
        text(draw, x1 - 12, yy, str(tick), 18, COLORS["muted"], anchor="rm")
    ticks = [3.1, 3.5, 4.0, 4.5] if state["chapter"] == 0 else [3.1, 7, 11, 15, 19, 22.5]
    for tick in ticks:
        xx = point(tick, 0)[0]
        draw.line([(xx, y2), (xx, y2 + 5)], fill=COLORS["muted"], width=1)
        text(draw, xx, y2 + 10, f"{tick:g}", 18, COLORS["muted"], anchor="mt")
    text(draw, 1860, 858, "仿真时间 / s", 16, COLORS["muted"], anchor="rt")
    points = []
    chart_time = min(time, end_time)
    for index in range(241):
        t = 3.1 + (end_time - 3.1) * index / 240
        if t > chart_time:
            break
        points.append(point(t, replay.rate(t)))
    points.append(point(chart_time, replay.rate(chart_time)))
    if len(points) > 1:
        draw.polygon([(x1, y2), *points, (points[-1][0], y2)], fill=COLORS["wifi_pale"])
        draw.line(points, fill=COLORS["wifi"], width=3, joint="curve")
    xx, yy = points[-1]
    dashed(draw, [(xx, y1), (xx, y2)], COLORS["pc5"], 2, 4, 5)
    draw.ellipse((xx - 5, yy - 5, xx + 5, yy + 5), fill=COLORS["wifi"])


def draw_metrics(draw, replay, state):
    time = state["time"]
    count = replay.count(time)
    values = [f"{100 * count / replay.total:.2f}%", f"{replay.switch_count(time)} 次"]
    titles = ["文件源帧收齐 / 恢复比例", "累计发送节点切换"]
    subtitles = [f"{count:,} / {replay.total:,} 个源帧", "切换沿用同一文件序号"]
    if state["chapter"] == 0:
        restored = replay.first_time[7] <= time
        waiting = replay.drop_time <= time
        values.append("已补齐" if restored else "待补帧" if waiting else "待注入")
        titles.append("诊断缺口 · 源帧 7")
        subtitles.append("PC5 反馈 → WiFi 补传")
    else:
        values.append(f"{bisect.bisect_right(replay.recovered_times, time)} 帧")
        titles.append("FEC 恢复的源帧")
        subtitles.append("本段开启 82 / 600 冗余")
    for k, color in enumerate((COLORS["wifi"], COLORS["navy"], COLORS["pc5"])):
        x1 = 978 + k * 310
        card(draw, (x1, 896, x1 + 294, 1028), COLORS["paper"], color, 16, 2)
        centered(draw, (x1, 907, x1 + 294, 937), titles[k], 20, COLORS["muted"], True)
        centered(draw, (x1, 939, x1 + 294, 995), values[k], 43, color, True)
        centered(draw, (x1, 996, x1 + 294, 1024), subtitles[k], 17, COLORS["muted"])


def render_frame(replays, state, index):
    image = Image.new("RGB", SIZE, COLORS["background"])
    draw = ImageDraw.Draw(image)
    draw.rectangle((0, 0, 1920, 112), fill=COLORS["wifi"])
    text(draw, 37, 19, "车辆移动中的文件传输、反馈补传与 WiFi 切换", 35, COLORS["paper"], True)
    text(draw, 39, 70, "WiFi 802.11ax 数据面 · NR-PC5 控制面 · SUMO 轨迹与 Sionna 信道驱动", 21, "#FAE7F0")
    card(draw, (1485, 27, 1884, 83), "#80003A", "#EAB6CD", 28, 2)
    centered(draw, (1485, 27, 1884, 83), "SUMO + Sionna RT + ns-3", 23, COLORS["paper"], True)
    replay = replays[state["chapter"]]
    draw_scene(draw, replay, state, index)
    draw_flow(draw, replay, state, index)
    draw_chart(draw, replay, state)
    draw_metrics(draw, replay, state)
    if state["chapter"] == 0:
        footer = "片段 1　补传功能诊断 · 5.3125 MiB · 关闭 FEC 并主动丢弃源帧 7；箭头按业务事件慢放。"
    else:
        footer = "片段 2　长文件第 1 轮 · 136 MiB · 业务于 22.5 s 停止，末尾在途帧接收后交付 88.70%；移动、切换与进度取自日志。"
    centered(draw, (28, 1040, 1892, 1072), footer, 19, COLORS["muted"])
    return image


POSES = []
POSE_TIMES = []


def load_pose():
    for row in csv.DictReader((INPUT / "mobility.csv").open()):
        if row["node"] == "0":
            POSE_TIMES.append(float(row["time_s"]))
            POSES.append(float(row["x"]))


def write_contact_sheet(paths, name):
    sheet = Image.new("RGB", (1920, 3 * 564), COLORS["border"])
    draw = ImageDraw.Draw(sheet)
    for index, (path, caption) in enumerate(paths):
        with Image.open(path) as image:
            thumb = image.convert("RGB").resize((960, 540), Image.Resampling.LANCZOS)
        x, y = index % 2 * 960, index // 2 * 564
        sheet.paste(thumb, (x, y))
        text(draw, x + 8, y + 541, caption, 16, COLORS["navy"])
    sheet.save(name)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--preview", action="store_true", help="Render six representative states before encoding the GIF")
    args = parser.parse_args()
    OUTPUT.mkdir(parents=True, exist_ok=True)
    (WORK / "previews").mkdir(exist_ok=True)
    load_pose()
    replays = [Replay(REPAIR), Replay(MOBILE)]
    plan = frame_plan(replays[0], replays[1])
    sample_phases = ["ready", "gap", "repair", "switch", "mobile", "deadline"]
    samples = []
    for phase in sample_phases:
        indices = [i for i, state in enumerate(plan) if state["phase"] == phase]
        index = indices[len(indices) // 2] if phase != "mobile" else indices[int(len(indices) * 0.6)]
        state = plan[index]
        path = WORK / "previews" / f"{phase}.png"
        render_frame(replays, state, index).save(path)
        samples.append((path, f"{phase} | t={state['time']:.6f} s"))
    write_contact_sheet(samples, WORK / "previews/contact-sheet.png")
    if args.preview:
        print(json.dumps({"preview": str(WORK / "previews/contact-sheet.png"), "frames": len(plan), "duration_s": len(plan) * FRAME_MS / 1000}, ensure_ascii=False))
        return

    palette_sample = Image.new("RGB", (960 * 3, 540 * 2))
    for index, (path, _) in enumerate(samples):
        with Image.open(path) as image:
            palette_sample.paste(image.resize((960, 540)), (index % 3 * 960, index // 3 * 540))
    palette = palette_sample.quantize(colors=240, method=Image.Quantize.MEDIANCUT)
    reserved = list(COLORS.values())[:16]
    palette.putpalette(palette.getpalette()[:720] + [v for color in reserved for v in bytes.fromhex(color[1:])])
    frames = []
    for index, state in enumerate(plan):
        image = render_frame(replays, state, index)
        frames.append(image.quantize(palette=palette, dither=Image.Dither.NONE))
        if index % 50 == 0:
            print(f"Rendered {index + 1}/{len(plan)} frames", flush=True)
    destination = OUTPUT / "车辆通信业务过程_实验回放版_20261210.gif"
    frames[0].save(destination, save_all=True, append_images=frames[1:], duration=FRAME_MS, loop=0, disposal=1, optimize=False)
    cover_index = next(i for i, state in enumerate(plan) if state["phase"] == "switch") + 5
    cover = OUTPUT / "车辆通信业务过程_关键帧_20261210.png"
    render_frame(replays, plan[cover_index], cover_index).save(cover)
    with Image.open(destination) as gif:
        duration_ms = 0
        for index in range(gif.n_frames):
            gif.seek(index)
            duration_ms += gif.info.get("duration", 0)
        assert duration_ms == len(plan) * FRAME_MS
        assert gif.size == SIZE and gif.info.get("loop") == 0
        encoded_frames = gif.n_frames
    receipt = {
        "output": str(destination),
        "cover": str(cover),
        "size": list(SIZE),
        "frames": encoded_frames,
        "planned_frames": len(plan),
        "duration_ms": duration_ms,
        "size_bytes": destination.stat().st_size,
        "gif_sha256": hashlib.sha256(destination.read_bytes()).hexdigest(),
        "repair": {"input": str(REPAIR), "forced_drop_seq": 7, "fec": False, "total_frames": replays[0].total, "complete_s": replays[0].complete},
        "mobile": {"input": str(MOBILE), "fec": True, "total_frames": replays[1].total, "delivered_frames": replays[1].progress_values[-1], "delivered_pct": 100 * replays[1].progress_values[-1] / replays[1].total, "app_stop_s": 22.5, "last_arrival_s": replays[1].progress_times[-1], "handovers": len(replays[1].switches), "fec_recovered_frames": len(replays[1].recovered_times), "complete": replays[1].complete is not None},
        "visualization": {"road_and_device_geometry": "schematic, horizontal car position follows the recorded SUMO trace", "packets": "arrows and moving particles illustrate the current business action, not individual PHY transmissions", "chart": "unique source-frame arrivals plus modeled FEC recovery, trailing 0.5-second window", "timing": "chapter 1 slows down key diagnostic events; chapter 2 linearly maps 3.1 to 22.5 simulation seconds"},
        "inputs": {},
    }
    for folder in (REPAIR, MOBILE):
        for name in ("packets.csv", "run-summary.json", "run-manifest.json"):
            path = folder / name
            receipt["inputs"][str(path.relative_to(PROJECT))] = hashlib.sha256(path.read_bytes()).hexdigest()
    (WORK / "frame-plan.json").write_text(json.dumps(plan, ensure_ascii=False, indent=2))
    (WORK / "animation-receipt.json").write_text(json.dumps(receipt, ensure_ascii=False, indent=2))
    print(json.dumps(receipt, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
