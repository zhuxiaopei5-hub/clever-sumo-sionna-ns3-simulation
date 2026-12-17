import re
import math
import xml.etree.ElementTree as ET
from pathlib import Path

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt

pattern = re.compile(
    r"CONTROL_EVENT,t=([\d.eE+-]+),veh=veh5,"
    r"event=(DENM_RX|DENM_TIMEOUT),max_kmh=([\d.eE+-]+)"
)
events = []
for line in Path("results/control-p0-events.log").read_text().splitlines():
    match = pattern.search(line)
    if match:
        events.append((
            float(match[1]), match[2], float(match[3])
        ))

if not events:
    raise ValueError("没有找到 veh5 的控制事件")

times, speeds = [], []
for _, elem in ET.iterparse(
    "results/traffic-on-40-p0-events.xml", events=("end",)
):
    if elem.tag != "timestep":
        continue
    times.append(float(elem.attrib["time"]))
    speed = math.nan
    for vehicle in elem.iter("vehicle"):
        if vehicle.attrib["id"] == "veh5":
            speed = float(vehicle.attrib["speed"]) * 3.6
            break
    speeds.append(speed)
    elem.clear()

if not any(math.isfinite(v) for v in speeds):
    raise ValueError("轨迹中没有找到 veh5")

fig, (ax1, ax2) = plt.subplots(
    2, 1, figsize=(10, 6), sharex=True
)
ax1.plot(times, speeds, color="#1565c0", label="Actual speed")
ax1.axhline(40, color="gray", linestyle="--", linewidth=1)
ax1.axhline(75, color="gray", linestyle=":", linewidth=1)
ax1.set_ylabel("Actual speed (km/h)")
ax1.set_ylim(bottom=0)
ax1.set_title("veh5: control events and actual speed, 0 dBm")
ax1.legend()

event_times = [e[0] for e in events]
limits = [e[2] for e in events]
ax2.step(
    event_times + [times[-1]],
    limits + [limits[-1]],
    where="post", color="#555555", linewidth=1.2
)

for kind, label, color, marker in [
    ("DENM_RX", "DENM received", "#2e7d32", "o"),
    ("DENM_TIMEOUT", "Reception timeout", "#e65100", "x"),
]:
    selected = [e for e in events if e[1] == kind]
    ax2.scatter(
        [e[0] for e in selected], [e[2] for e in selected],
        label=label, color=color, marker=marker, zorder=3
    )

ax2.set_ylabel("App max speed (km/h)")
ax2.set_xlabel("Simulation time (s)")
ax2.set_yticks([40, 75])
ax2.set_ylim(30, 85)
ax2.legend()

for ax in (ax1, ax2):
    ax.grid(True, alpha=0.25)
ax2.set_xlim(0, times[-1])
fig.tight_layout()

output = Path("/workspace/results/veh5-control-events.png")
output.parent.mkdir(parents=True, exist_ok=True)
fig.savefig(output, dpi=180)
plt.close(fig)
print("PLOT_OK:", output)
