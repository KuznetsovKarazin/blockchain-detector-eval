"""Recompute the nine F calibrations and three S histories on the later weeks.

This post hoc check uses the TV15 score tails, independently of the TV18
cache-based implementation. The published TV18 tables are comparison targets.
Run with Python 3.12 from an extracted archive, no Git or network required.
"""
from __future__ import annotations

import argparse
import csv
import json
import math
from collections import Counter, defaultdict
from pathlib import Path

import tv15_compact_replay as compact

ROOT = compact.ROOT
TV18 = Path("results/kan/tv18_20261222")
HISTORIES = {3600: 5, 7200: 10, 10800: 15}
require = compact.require


def fixed_cutoff(pool, budget):
    """Include whole tied groups only. `pool` must include rank budget + 1."""
    scores = sorted(pool, reverse=True)
    require(0 < budget < len(scores), "Insufficient calibration scores")
    k = budget
    while k and scores[k - 1] == scores[k]:
        k -= 1
    return scores[k - 1] if k else math.nextafter(scores[0], math.inf)


def calibrate():
    reference = compact.thresholds()  # also checks dates, pool size and TV11
    days = json.loads((ROOT / compact.SOURCE / "calibration.json").read_text())["top_scores"]
    cuts = {}
    for model in compact.MODELS:
        for omit in ["all", *sorted(days)]:
            use = [d for d in days if d != omit]
            pool = (s for d in use for s in days[d][model])
            cuts[model, omit] = fixed_cutoff(pool, 10 * len(use))
        require(cuts[model, "all"] == reference[model][10], f"TV11 cutoff: {model}")
    rows = compact.read(TV18 / "f_thresholds.csv")
    targets = {(r["model"], r["variant"]): float(r["threshold"]) for r in rows}
    require(len(rows) == len(targets) == 27 and cuts == targets, "TV18 calibration mismatch")
    return cuts


def historical_cutoff(parts, j, lookback, rank):
    """Select the rank-th score among complete past update intervals only."""
    scores = Counter()
    upper = -1
    for i in range(j - lookback, j):
        require(i in parts and parts[i], f"Missing history at chunk {i}")
        for bound, pairs in parts[i]:
            upper = max(upper, bound)
            scores.update(dict(pairs))
    for value in sorted(scores, reverse=True):
        rank -= scores[value]
        if rank <= 0:
            require(value > upper, "Insufficient retained history")
            return value
    raise ValueError("Too few past scores")


def replays(windows, records, cuts):
    for wid, dates in windows.items():
        anchor = records[dates[2]]["first"]
        require(all(records[d]["anchor"] == anchor for d in dates), f"Anchor: {wid}")
        for model in compact.MODELS:
            parts = defaultdict(list)
            for d in dates:
                for (j, _), tail in zip(records[d]["parts"], records[d][model], strict=True):
                    parts[j].append(tail)
            cache = {}
            fixed = {"F" if v == "all" else "F_without_" + v: t
                     for (m, v), t in cuts.items() if m == model}
            for d in dates[2:]:
                count = Counter()
                for (j, _), tail in zip(records[d]["parts"], records[d][model], strict=True):
                    require(j >= 0 and anchor + j * compact.CHUNK - max(HISTORIES)
                            >= records[dates[0]]["first"], f"Incomplete history: {d}")
                    # At midnight the same update interval may be split over two dates.
                    if j not in cache:
                        cache[j] = {
                            f"S_{h}": historical_cutoff(parts, j, h // compact.CHUNK, b)
                            for h, b in HISTORIES.items()
                        }
                    for name, threshold in (fixed | cache[j]).items():
                        count[name] += compact.count(tail, threshold)[0]
                for policy in sorted(count):
                    yield wid, d, model, policy, count[policy]


def replay(output):
    windows = compact.calendar()
    records = compact.read_tails(windows)
    cuts = calibrate()
    rows = [r for r in compact.read(TV18 / "daily.csv") if r["calendar"] == "X11"]
    targets = {(r["window_id"], r["date"], r["model"], r["policy"]): int(r["alarms"])
               for r in rows}
    computed = list(replays(windows, records, cuts))
    require(len(rows) == len(targets) == len(computed) == 1512, "X11 row count or duplicates")
    require(len({r[:-1] for r in computed}) == len(computed), "Duplicate replay key")
    for *key, observed in computed:
        require(targets.get(tuple(key)) == observed, f"TV18 count mismatch: {key}")
    output.mkdir(parents=True, exist_ok=True)
    with (output / "x11_counts.csv").open("w", newline="", encoding="utf-8") as f:
        writer = csv.writer(f, lineterminator="\n")
        writer.writerow(["window_id", "date", "model", "policy", "alarms"])
        writer.writerows(computed)
    with (output / "fixed_cutoffs.csv").open("w", newline="", encoding="utf-8") as f:
        writer = csv.writer(f, lineterminator="\n")
        writer.writerow(["model", "omitted_date_or_all", "threshold"])
        writer.writerows((m, d, t) for (m, d), t in sorted(cuts.items()))
    print("TV18 replay from archived tails passed: 27 fixed cutoffs and 1,512 X11 counts.")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, required=True)
    replay(parser.parse_args().output)
