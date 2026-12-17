import math
import xml.etree.ElementTree as ET
from pathlib import Path

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt

vehicle_id = "veh5"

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

    if not any(math.isfinite(speed) for speed in speeds):
        raise ValueError(f"{path} 中没有找到 {vehicle_id}")
    return times, speeds

fig, ax = plt.subplots(figsize=(10, 4.8))

for path, label, color in [
    ("results/traffic-on.xml", "CAM on", "#1565c0"),
    ("results/traffic-off.xml", "CAM off", "#e65100"),
]:
    times, speeds = read_speed(path)
    ax.plot(times, speeds, label=label, color=color, linewidth=1.4)

ax.set_title(f"{vehicle_id}: speed with CAM on / off")
ax.set_xlabel("Simulation time (s)")
ax.set_ylabel("Speed (km/h)")
ax.set_ylim(bottom=0)
ax.grid(True, alpha=0.25)
ax.legend()
fig.tight_layout()

output = Path("/workspace/results/veh5-speed-comparison.png")
output.parent.mkdir(parents=True, exist_ok=True)
fig.savefig(output, dpi=180)
plt.close(fig)
print(f"PLOT_OK: {output}")
