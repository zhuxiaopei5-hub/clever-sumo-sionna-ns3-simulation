"""Verify the source snapshot and 18 original runs, then reanalyze six B/C pairs offline."""
import argparse
import concurrent.futures
import hashlib
import json
from pathlib import Path
import subprocess
import sys

ROOT = Path(__file__).resolve().parents[1]
LAB = ROOT / "work/ivb/ivb-fixed"
EVIDENCE = ROOT / "evidence"
GROUPS = ("native-d5", "urban-nlosv-d5")


def check(value, label):
    if not value:
        raise ValueError(f"Check failed for {label}")


def verify():
    sources = json.loads((LAB/"source-reference/manifest.json").read_text())["files"]
    for item in sources:
        for folder in (LAB/"source-reference/ns-3-dev", ROOT/"ivb-code-export/ns-3-dev"):
            path = folder / item["path"]
            check(hashlib.sha256(path.read_bytes()).hexdigest() == item["sha256"], path)
    for name, target in json.loads((LAB/"results/final-verification.json").read_text())["analysis_sha256"].items():
        check(hashlib.sha256((LAB/name).read_bytes()).hexdigest() == target, name)
    expected = {f"{group}_{case}-seed{seed}.tar.zst" for group in GROUPS
                for case in ("A3", "B", "C") for seed in (1, 2, 3)}
    files = {}
    for line in (EVIDENCE/"SHA256SUMS").read_text().splitlines():
        digest, name = line.split()
        files[name] = digest
    check(set(files) == expected, "archive list")
    for name, digest in files.items():
        check(hashlib.sha256((EVIDENCE/name).read_bytes()).hexdigest() == digest, name)
    print(f"PASS {len(sources)} source references, 5 analysis scripts, {len(files)} archives", flush=True)
    return files


def analyze(out, group, seed):
    runs = out/"runs"/group
    label = f"{group}-seed{seed}"
    result = out/"results"/label
    saved = LAB/"results"/label
    result.mkdir(parents=True)
    with (result/"analysis.log").open("w") as log:
        for script, cases in [("analyze_fixed.py", ["B", "C"]), ("summarize_blockage.py", ["C"])]:
            cmd = [sys.executable, "-B", str(LAB/script)]
            cmd.extend(str(runs/f"{c}-seed{seed}") for c in cases)
            subprocess.run(cmd+["--output", str(result)], check=True, stdout=log)
    for filename in ("summary.json", "blockage_summary.json"):
        def load(folder):
            obj = json.loads((folder/filename).read_text())
            for key in ("B", "C"):
                obj.pop(key, None)  # Absolute run paths vary across machines.
            return obj
        check(load(result) == load(saved), label+"/"+filename)
    for filename in ("strict-metrics.csv", "blockage_intervals.csv", "blockage_links.csv"):
        check((result/filename).read_text() == (saved/filename).read_text(), label+"/"+filename)
    print("PASS", label, flush=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, help="fresh directory for extraction and replay")
    parser.add_argument("--jobs", type=int, default=1)
    parser.add_argument("--plot", action="store_true", help="also reproduce both SINR figures")
    args = parser.parse_args()
    files = verify()
    if not args.output:
        return
    out = args.output.resolve()
    out.mkdir(parents=True, exist_ok=False)
    (out/"runs").mkdir()
    for name in sorted(files):
        subprocess.run(["tar", "--zstd", "--no-same-owner", "-xf", str(EVIDENCE/name),
                        "-C", str(out/"runs")], check=True)
        expected = out/"runs"/name.split(".tar.")[0].replace("_", "/")
        check((expected/"DONE").is_file(), expected)
    with concurrent.futures.ThreadPoolExecutor(args.jobs) as pool:
        jobs = [pool.submit(analyze, out, g, s) for g in GROUPS for s in (1, 2, 3)]
        for job in jobs:
            job.result()
    if args.plot:
        for g in GROUPS:
            figure = out/"results"/f"{g}-sinr.png"
            subprocess.run([sys.executable, "-B", str(LAB/"plot_fixed.py"), str(out/"runs"/g),
                            "--output", str(figure), "--results", str(out/"results")], check=True)
            plotted = json.loads(figure.with_suffix(".json").read_text())
            original = json.loads((LAB/"results"/f"{g}-sinr.json").read_text())
            for key in ["seeds", "cohorts_by_seed", "statistics", "histogram_bin_width_db"]:
                check(plotted[key] == original[key], g+"/"+key)
            print("PASS", g, "plot statistics")


if __name__ == "__main__":
    main()
