import math
import xml.etree.ElementTree as ET
from pathlib import Path

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt

vehicle_id = "veh8"

def read_speed(path):
    times, speeds = [], []
    for _, elem in ET.iterparse(path, events=("end",)):
        if elem.tag != "timestep":
            continue
        times.append(float(elem.attrib["time"]))
        speed = math.nan
        for vehicle in elem.iter("vehicle"):
            if vehicle.attrib["id"] == vehicle_id:
                speed = float(vehicle.attrib["speed"]) * 3.6
                break
        speeds.append(speed)
        elem.clear()

    valid = [v for v in speeds if math.isfinite(v)]
    if not valid:
        raise ValueError(f"{path} 中没有找到 {vehicle_id}")
    return times, speeds, sum(valid) / len(valid)

fig, ax = plt.subplots(figsize=(10, 4.8))

for path, label, color in [
    ("results/traffic-10-40-p23.xml", "10 vehicles", "#1565c0"),
    ("results/traffic-20-40-p23.xml", "20 vehicles", "#e65100"),
]:
    times, speeds, mean_speed = read_speed(path)
    print(f"{vehicle_id}, {label}: 平均速度 {mean_speed:.2f} km/h")
    ax.plot(times, speeds, label=label, color=color, linewidth=1.4)

ax.axhline(40, color="gray", linestyle="--",
           linewidth=1, label="Speed advice: 40 km/h")
ax.set_title(f"{vehicle_id}: effect of vehicle count")
ax.set_xlabel("Simulation time (s)")
ax.set_ylabel("Speed (km/h)")
ax.set_ylim(bottom=0)
ax.grid(True, alpha=0.25)
ax.legend()
fig.tight_layout()

output = Path("/workspace/results/veh8-10-vs-20.png")
output.parent.mkdir(parents=True, exist_ok=True)
fig.savefig(output, dpi=180)
plt.close(fig)
print("PLOT_OK:", output)
