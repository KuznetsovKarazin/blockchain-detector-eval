"""Rebuild the post hoc TV19 results and their content manifest offline."""

import argparse
import csv
import hashlib
import json
import subprocess
import sys
from datetime import date, timedelta
from pathlib import Path

import tv15_compact_replay as compact

ROOT = compact.ROOT
K = Path("results/kan")
TV12 = K / "tv12_20261220"
TV15 = K / "tv15_20261222"
TV18 = K / "tv18_20261222"
RUNS = {
    "replay": "tv19_compact_replay.py",
    "workload": "tv19_workload_checks.py",
    "monitors": "tv19_monitor_checks.py",
}
FILES = {
    *compact.INPUTS,
    K / "k4_20261024_204829/features.parquet",
    K / "tv4_20261031_005129/monitors_by_day.csv",
    TV12 / "attack_day_workload.csv",
    TV12 / "window_inventory.csv",
    K / "tv13_20261221/resample_summary.csv",
    K / "tv14_20261221/sampling_summary.csv",
    TV15 / "manifest_analyze.json",
    TV18 / "manifest.json",
    Path("results/transactions/tv8_20261103_222347/em_positive_control.csv"),
    Path("results/transactions/tv8_20261103_222347/em_positive_control_summary.csv"),
}
CODE = {Path("scripts") / name for name in [
    "tv15_compact_replay.py", "tv18_review_sensitivity.py", "tv19_reproduce.py", *RUNS.values()
]} | {Path("requirements-tv.txt")}


def check_tv18():
    """Verify the exact source that the original dirty-worktree digest identifies."""
    meta = json.loads((ROOT / TV18 / "manifest.json").read_text())
    name = "scripts/tv18_review_sensitivity.py"
    compact.require(meta["dirty_files"] == [name] and meta["git_dirty"] is True,
                    "Unexpected TV18 source history")
    # Match git_code_state in src/bal/utils/repro.py for one untracked file.
    diff = f"\n+++ untracked {name}\n" + (ROOT / name).read_text(encoding="utf-8")
    compact.require(hashlib.sha256(diff.encode()).hexdigest() == meta["diff_sha256"],
                    "TV18 script does not match the recorded run")
    return FILES | {Path(p) for p in meta["data"]} | {TV18 / p for p in meta["output_sha256"]}


def inventory():
    """Include the history and attack files omitted by the original score_dates field."""
    days = {}

    def add(d, role):
        compact.require(d not in days, f"Duplicate cache role: {d}")
        days[d] = role

    def span(start, end, size, role):
        first = date.fromisoformat(start)
        for i in range(size):
            d = (first + timedelta(days=i)).isoformat()
            add(d, role)
        compact.require(d == end, f"Unexpected span: {start}")

    for d in json.loads((ROOT / compact.R11 / "dates.json").read_text())["quiet_days"]:
        if d.startswith("2024-"):
            add(d, "calibration")
    for row in compact.read(TV12 / "window_inventory.csv"):
        if row["availability"] == "available":
            for role, n in [("history", 2), ("evaluation", 7)]:
                span(row[role + "_start_utc"], row[role + "_end_utc"], n, "X8b_" + role)
    for row in compact.read(TV15 / "calendar.csv"):
        add(row["date"], "X11_" + row["role"])
    for d in sorted({r["date"] for r in compact.read(TV12 / "attack_detection.csv")}):
        span((date.fromisoformat(d) - timedelta(days=2)).isoformat(),
             (date.fromisoformat(d) - timedelta(days=1)).isoformat(), 2, "attack_history")
        add(d, "attack")
    tv15 = json.loads((ROOT / TV15 / "manifest_analyze.json").read_text())
    digests = {Path(k).stem: v for k, v in tv15["data"].items() if k.endswith(".npz")}
    compact.require(len(days) == 227 and len(digests) == 62 and
                    set(digests) == {d for d, r in days.items()
                                     if r == "calibration" or r.startswith("X11_")},
                    "Inconsistent cache inventory")
    return [(d, role, role == "attack", digests.get(d, "")) for d, role in sorted(days.items())]


def build(output):
    inputs = check_tv18()
    output.mkdir(parents=True, exist_ok=True)
    compact.require(not any(output.iterdir()), "Use an empty output directory")
    with (output / "tv18_score_inventory.csv").open("w", newline="", encoding="utf-8") as f:
        writer = csv.writer(f, lineterminator="\n")
        writer.writerow(["date", "role", "needs_tx_hash", "tv15_npz_sha256"])
        writer.writerows(inventory())
    for folder, script in RUNS.items():
        subprocess.run([sys.executable, "-B", "scripts/" + script, "--output", str(output / folder)],
                       check=True, cwd=ROOT, stdout=subprocess.DEVNULL)
    tables = sorted(output.glob("**/*.csv"))
    compact.require(len(tables) == 15, "Expected 15 TV19 tables")
    compact.save(output / "manifest.json", {
        "analysis": "TV19", "post_hoc": True,
        "input_snapshot": "45b1619b833e59a8c2dccd8c4e8323305d812648",
        "command": "python scripts/tv19_reproduce.py --output <empty-directory>",
        "reference_environment": "Linux x86_64, CPython 3.12.16, requirements-tv.txt",
        "code_sha256": {p.as_posix(): compact.sha(ROOT / p) for p in CODE},
        "data": {p.as_posix(): compact.sha(ROOT / p) for p in inputs},
        "output_sha256": {p.relative_to(output).as_posix(): compact.sha(p) for p in tables},
        "replay": {"source": "TV15 calibration and score tails", "fixed_cutoffs": 27,
                   "calendar": "X11", "days": 42, "counts": 1512},
        "table_checks": {"baseline_counts": 840, "daily_rows": 5040,
                         "summary_rows": 72, "priority_rows": 78},
        "raw_ethereum_reextracted": False, "full_npz_queues_reranked": False,
    })
    print("TV19: 15 CSVs and content manifest rebuilt from archived inputs.")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, required=True)
    build(parser.parse_args().output.resolve())
