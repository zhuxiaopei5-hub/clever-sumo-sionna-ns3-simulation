#!/usr/bin/env python3
"""Plot the SINR distribution of received packets per case, pooled over seeds, and list its peaks.

Usage (in a container, whose venv has matplotlib): plot_sinr.py <group-dir> <out.png>
"""
import csv
import sys
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np

CASES = {"A3": ("A3: ms-van3t, Sionna LOS", "#2a78d6"), "B": ("B: Sionna LOS + 3GPP power", "#eb6834"),
         "C": ("C: VaN3Twin", "#1baf7a")}
TECHS = {"NR-V2X": "NR-V2X", "DSRC": "802.11p"}
BINS = np.arange(-5, 71, 1.0)
PEAK_PROMINENCE = 0.15  # Share of the highest bin a peak must rise above the valley beside it.


def read(group, case):
    values = {t: [] for t in TECHS}
    for run in sorted(group.glob(f"{case}-seed*")):
        with (run / "rx.csv").open() as f:
            for row in csv.DictReader(f):
                values[row["technology"]].append(float(row["sinr"]))
    return values


def density(values):
    counts, _ = np.histogram(values, BINS, density=True)
    return np.convolve(counts, np.ones(3) / 3, mode="same")


def peaks(curve):
    """Local maxima standing clear of the deepest valley towards any higher point."""
    found = []
    for i in range(1, len(curve) - 1):
        if curve[i] < curve[i - 1] or curve[i] <= curve[i + 1]:
            continue
        left, right = curve[:i + 1], curve[i:]
        higher_left = np.nonzero(left > curve[i])[0]
        higher_right = np.nonzero(right > curve[i])[0]
        floor_left = left[higher_left[-1]:].min() if len(higher_left) else left.min()
        floor_right = right[:higher_right[0] + 1].min() if len(higher_right) else right.min()
        if curve[i] - max(floor_left, floor_right) >= PEAK_PROMINENCE * curve.max():
            found.append(float(BINS[i] + 0.5))
    return found


def style(ax, title):
    ax.set_title(title, loc="left", fontsize=11, color="#0b0b0b")
    ax.set_xlabel("SINR of received packets [dB]", color="#52514e")
    ax.grid(axis="y", color="#e8e7e3", linewidth=0.8)
    ax.tick_params(colors="#52514e", length=0)
    for side in ("top", "right", "left"):
        ax.spines[side].set_visible(False)
    ax.spines["bottom"].set_color("#b5b4ad")


def main():
    group, out = Path(sys.argv[1]), sys.argv[2]
    data = {case: read(group, case) for case in CASES}
    fig, axes = plt.subplots(1, 2, figsize=(10, 4), sharey=True, dpi=160)
    for ax, (tech, title) in zip(axes, TECHS.items()):
        for case, (label, color) in CASES.items():
            curve = density(data[case][tech])
            ax.plot(BINS[:-1] + 0.5, curve, color=color, linewidth=2, label=label)
            print(f"{tech} {case}: n={len(data[case][tech])} peaks at {peaks(curve)} dB")
        style(ax, title)
    axes[0].set_ylabel("Share of packets per dB", color="#52514e")
    handles, labels = axes[0].get_legend_handles_labels()
    fig.legend(handles, labels, loc="upper center", ncol=3, frameon=False, fontsize=10)
    fig.tight_layout(rect=(0, 0, 1, 0.93))
    fig.savefig(out, facecolor="#fcfcfb")


if __name__ == "__main__":
    main()
