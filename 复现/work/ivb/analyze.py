#!/usr/bin/env python3
"""Summarize a Section IV-B run group: PRR, SINR statistics and packet-reception DR.

Usage: analyze.py <group-dir> [seed]
Reads <group-dir>/<case>-seed<N>/{ns3.log,rx.csv}. Only finished runs (DONE) count.
DR = |R delta M| / |R union M| over received packets, keyed by (msg, gen, rx, tx).
Only runs with the same seed are compared: the seed shifts message generation times,
so these keys do not line up across seeds.
"""
import csv
import re
import statistics as st
import sys
from collections import defaultdict
from pathlib import Path

CASES = ("A", "A2", "A3", "B", "C")
TECHS = ("DSRC", "NR-V2X")
LOG_TECH = {"802.11p": "DSRC", "NR-V2X": "NR-V2X"}


def read_prr(log):
    prr, tech = {}, None
    for line in log.read_text(errors="replace").splitlines():
        if line.startswith("Metric Supervisor statistics for"):
            tech = LOG_TECH[line.split()[-1]]
        elif line.startswith("Average PRR:") and tech:
            prr[tech] = float(line.split()[-1])
    return prr


def read_rx(path):
    keys, sinr, nlos = {t: set() for t in TECHS}, {t: [] for t in TECHS}, {t: 0 for t in TECHS}
    with path.open() as f:
        for row in csv.DictReader(f):
            tech = row["technology"]
            keys[tech].add((row["msg"], row["gen"], row["rx"], row["tx"]))
            sinr[tech].append(float(row["sinr"]))
            nlos[tech] += row["los"] == "0"
    return keys, sinr, nlos


def dr(r, m):
    union = r | m
    return len(r ^ m) / len(union) if union else float("nan")


def fmt(values):
    return f"{st.mean(values):.3f} (n={len(values)})" if values else "-"


def main():
    group = Path(sys.argv[1])
    only = sys.argv[2] if len(sys.argv) > 2 else None
    runs = defaultdict(dict)
    for run in sorted(group.iterdir()):
        match = re.fullmatch(r"(\w+)-seed(\d+)", run.name)
        if not match or (only and match[2] != only):
            continue
        if (run / "DONE").exists():
            runs[match[1]][match[2]] = run
        else:
            print(f"skipped, not finished: {run.name}")

    data = {c: {s: read_rx(r / "rx.csv") for s, r in runs[c].items()} for c in CASES if c in runs}

    print("\n## PRR (mean over seeds)")
    print("case | 802.11p | NR-V2X")
    for case in data:
        prr = [read_prr(runs[case][s] / "ns3.log") for s in data[case]]
        print(case, "|", " | ".join(fmt([p[t] for p in prr if t in p]) for t in TECHS))

    print("\n## SINR of received packets [dB] and NLOS share")
    for case in data:
        for tech in TECHS:
            values = [v for d in data[case].values() for v in d[1][tech]]
            if not values:
                continue
            nlos = sum(d[2][tech] for d in data[case].values())
            # Without Sionna the example logs los=0 for every packet.
            share = f"{nlos / len(values):.3f}" if case in ("A3", "B", "C") else "n/a"
            print(f"{case} {tech}: n={len(values)} mean={st.mean(values):.2f} "
                  f"stdev={st.pstdev(values):.2f} nlos_share={share}")

    print("\n## Packet-reception DR (per-seed mean)")
    for a, b in (("B", "C"), ("A2", "C"), ("A", "C"), ("A2", "B")):
        if a not in data or b not in data:
            continue
        seeds = sorted(data[a].keys() & data[b].keys())
        for tech in TECHS:
            values = [dr(data[a][s][0][tech], data[b][s][0][tech]) for s in seeds]
            print(f"{a} vs {b} {tech}: {fmt(values)}")


if __name__ == "__main__":
    main()
