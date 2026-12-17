#!/usr/bin/env python3
"""Plot the SINR of received packets with both technologies pooled, as in the paper's Figure 7.

Usage (in a container, whose venv has matplotlib): plot_sinr_pooled.py <d3-group> <d5-group> <out.png>
Prints each curve's peaks and how far it is from a normal curve with the same mean and spread.
"""
import sys
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np

from plot_sinr import BINS, CASES, density, peaks, read, style


def pooled(group, case):
    return np.array([v for values in read(group, case).values() for v in values])


def report(name, values, curve):
    mean, std = values.mean(), values.std()
    centres = BINS[:-1] + 0.5
    normal = np.exp(-((centres - mean) / std) ** 2 / 2) / (std * np.sqrt(2 * np.pi))
    histogram, _ = np.histogram(values, BINS, density=True)
    # Half the summed gap between the two curves: 0 is the same shape, 1 has no overlap.
    distance = np.abs(histogram - normal).sum() / 2
    skew = ((values - mean) ** 3).mean() / std ** 3
    kurtosis = ((values - mean) ** 4).mean() / std ** 4 - 3
    print(f"{name}: n={len(values)} mean={mean:.2f} std={std:.2f} skew={skew:.2f} "
          f"excess_kurtosis={kurtosis:.2f} distance_from_normal={distance:.3f} peaks={peaks(curve)}")


def main():
    d3, d5, out = Path(sys.argv[1]), Path(sys.argv[2]), sys.argv[3]
    panels = ((d3, "Max 3 interactions, 3 seeds"), (d5, "Max 5 interactions, seed 1"))
    fig, axes = plt.subplots(1, 2, figsize=(10, 4), sharey=True, dpi=160)
    for ax, (group, title) in zip(axes, panels):
        for case, (label, color) in CASES.items():
            if not any(group.glob(f"{case}-seed*")):
                continue
            values = pooled(group, case)
            curve = density(values)
            ax.plot(BINS[:-1] + 0.5, curve, color=color, linewidth=2, label=label)
            report(f"{group.name} {case}", values, curve)
        style(ax, title)
    axes[0].set_ylabel("Share of packets per dB", color="#52514e")
    handles, labels = axes[0].get_legend_handles_labels()
    fig.legend(handles, labels, loc="upper center", ncol=3, frameon=False, fontsize=10)
    fig.tight_layout(rect=(0, 0, 1, 0.93))
    fig.savefig(out, facecolor="#fcfcfb")


if __name__ == "__main__":
    main()
