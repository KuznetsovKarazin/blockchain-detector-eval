"""Reproduce TV15 X11 alert counts from score tails with the standard library.

    python scripts/tv15_compact_replay.py --run /tmp/tv15-replay

Each day is split at the 300-block update boundaries of its window. For
each model, each part stores the union of the top 50 scores of the part
and the top 1,024 scores of the day that belong to the part, including
ties. Each record contains the greatest omitted score (-1 if none) and
descending [score, multiplicity] pairs. The replay rejects a cutoff if
an omitted value could affect the result. It tests the released scores,
not the upstream blockchain extraction or model fits.
"""
from __future__ import annotations

import argparse
import csv
import hashlib
import json
import lzma
import math
from collections import Counter, defaultdict
from datetime import date, timedelta
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
R11 = Path("results/kan/tv11_20261104")
R15 = Path("results/kan/tv15_20261221")
SOURCE = Path("results/kan/tv15_replay_20261222")
INPUTS = (SOURCE / "compact.json", SOURCE / "tails.jsonl.xz", SOURCE / "calibration.json",
          SOURCE / "aws.csv", R15 / "calendar.csv", R15 / "days.csv", R15 / "curves_windows.csv",
          R11 / "dates.json", R11 / "full_days.csv")
MODELS = ("logreg", "rf", "lgbm")
GRID = (1, 2, 3, 5, 7, 10, 15, 20, 30, 50)
F, S = "fixed_quiet_full", "sequential_24h"
CHUNK, HISTORY = 300, 24


def require(condition, message):
    if not condition:
        raise ValueError(message)


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def read(path):
    with (ROOT / path).open(encoding="utf-8-sig", newline="") as stream:
        return list(csv.DictReader(stream))


def save(path, obj):
    path.write_text(json.dumps(obj, sort_keys=True, indent=2, allow_nan=False) + "\n", encoding="utf-8")


def calendar():
    windows = defaultdict(list)
    for r in read(R15 / "calendar.csv"):
        days = windows[r["window_id"]]
        require(r["role"] == ("history" if len(days) < 2 else "evaluation"), "Unexpected day role")
        days.append(r["date"])
    require(len(windows) == 6, "Expected six windows")
    for i, (wid, days) in enumerate(windows.items()):
        start = date(2026, 9, 28) + timedelta(days=14*i)
        require(wid == start.strftime("w%Y%m%d") and
                days == [(start + timedelta(days=j)).isoformat() for j in range(-2, 7)], "TV15 calendar")
    return windows


def thresholds():
    # For b <= 50 and eight days the top 401 of each day determine the
    # pooled top 401. The extra item identifies ties crossing the budget.
    days = [d for d in json.loads((ROOT / R11 / "dates.json").read_text())["quiet_days"] if d[:4] == "2024"]
    cal = json.loads((ROOT / SOURCE / "calibration.json").read_text())
    scores = cal["top_scores"]
    require(len(days) == len(set(days)) == 8 and set(days) == set(scores) and cal["K"] == 401, "Calibration")
    old = read(R11 / "full_days.csv")
    out = {}
    for m in MODELS:
        require(all(len(scores[d][m]) == cal["K"] for d in days), "Incomplete calibration scores")
        pool = sorted((v for d in days for v in scores[d][m]), reverse=True)
        require(all(0 <= v <= 1 for v in pool), "Invalid calibration score")
        out[m] = {}
        for b in GRID:
            k = len(days) * b
            while k and pool[k] == pool[k-1]:
                k -= 1
            out[m][b] = pool[k-1] if k else math.nextafter(pool[0], math.inf)
            if b in (1, 10):
                ref = {float(r["threshold"]) for r in old if r["strategy"] == F and r["part"] == "quiet_test"
                       and r["model"] == m and int(r["budget"]) == b}
                require(ref == {out[m][b]}, f"TV11 fixed threshold mismatch: {m}, {b}")
    return out


def read_tails(windows):
    meta = json.loads((ROOT / SOURCE / "compact.json").read_text())
    path = ROOT / SOURCE / "tails.jsonl.xz"
    require(sha(path) == meta["tails_sha256"] and meta["chunk_top"] == max(GRID), "Score tail digest or depth")
    dates = [d for days in windows.values() for d in days]
    with lzma.open(path, "rt", encoding="utf-8") as stream:
        rows = [json.loads(line) for line in stream]
    require([r["date"] for r in rows] == meta["dates"] == dates, "Incomplete or reordered score days")
    require(len({r["receipts"]["models_sha256"] for r in rows}) == 1, "Inconsistent model digests")
    days, aws = read(R15 / "days.csv"), read(SOURCE / "aws.csv")
    require(len(days) == len(aws) == len(rows), "Day count")
    for r, ref, a in zip(rows, days, aws):
        d = r["date"]
        require(d == ref["date"] == a["date"] and r["wid"] == ref["window_id"] == a["window_id"]
                and d in windows[r["wid"]], f"Wrong day or window: {d}")
        require(r["n"] == int(ref["n_scored"]) == int(a["successful"]) and r["flash"] == int(ref["n_flash"]),
                f"Daily totals: {d}")
        require(int(a["first"]) <= r["first"] <= r["last"] <= int(a["last"]) and
                r["receipts"]["block_vector_sha256"] == a["block_vector_sha256"], f"Block ledger: {d}")
        start, end = ((r[k] - r["anchor"]) // CHUNK for k in ("first", "last"))
        parts = r["parts"]
        require([j for j, _ in parts] == list(range(start, end + 1)) and sum(n for _, n in parts) == r["n"],
                f"Missing or invalid block part: {d}")
        for m in MODELS:
            require(len(r[m]) == len(parts), f"Missing score part: {d}, {m}")
            for (_, n), (bound, groups) in zip(parts, r[m]):
                size = sum(c for v, c in groups)
                require(0 < min(n, max(GRID)) <= size <= n and (bound == -1) == (size == n),
                        f"Invalid retained size: {d}, {m}")
                require(all(0 <= v <= 1 and v > bound and type(c) is int and c > 0 for v, c in groups) and
                        all(x[0] > y[0] for x, y in zip(groups, groups[1:])), f"Invalid tail: {d}, {m}")
    return {r["date"]: r for r in rows}


def past_cutoffs(parts, j):
    """Pool only chunks [j-24, j). A chunk can span two adjacent dates."""
    counts = Counter()
    bound = -1
    for i in range(j - HISTORY, j):
        require(i in parts, f"Incomplete history at chunk {i}")
        for limit, groups in parts[i]:
            bound = max(bound, limit)
            counts.update(dict(groups))
    top = []
    for v in sorted(counts, reverse=True):
        top.extend([v] * min(counts[v], max(GRID) - len(top)))
        if len(top) == max(GRID):
            break
    require(len(top) == max(GRID) and top[-1] > bound, "Insufficient retained history")
    return {b: top[b-1] for b in GRID}


def count(tail, threshold):
    bound, groups = tail
    require(bound < threshold, "Omitted scores could change the alert count")
    above = ties = 0
    for v, n in groups:
        if v < threshold:
            break
        if v == threshold:
            ties = n
            break
        above += n
    return above + ties, ties, ties if threshold == 1.0 else 0


def replay(run):
    """Write all 2,520 checked counts and return the path to counts.csv."""
    windows = calendar()
    records = read_tails(windows)
    fixed = thresholds()
    rows = read(R15 / "curves_windows.csv")
    expected = {(r["date"], r["model"], int(r["budget"]), r["policy"]): int(r["alarms"]) for r in rows}
    require(len(rows) == len(expected) == 2520, "Incomplete or duplicate TV15 cells")
    cells = []
    for days in windows.values():
        origin = records[days[2]]["first"]
        require(all(records[d]["anchor"] == origin for d in days), "Chunk anchor")
        for m in MODELS:
            parts = defaultdict(list)
            for d in days:
                for (j, _), tail in zip(records[d]["parts"], records[d][m]):
                    parts[j].append(tail)
            for d in days[2:]:
                totals = Counter()
                for (j, _), tail in zip(records[d]["parts"], records[d][m]):
                    require(j >= 0 and origin + (j - HISTORY) * CHUNK >= records[days[0]]["first"],
                            f"Missing history on {d}")
                    for policy, thresholds_by_budget in ((F, fixed[m]), (S, past_cutoffs(parts, j))):
                        for b, t in thresholds_by_budget.items():
                            for i, value in enumerate(count(tail, t)):
                                totals[policy, b, i] += value
                for policy in (F, S):
                    for b in GRID:
                        n, ties, ones = (totals[policy, b, i] for i in range(3))
                        ref = expected[d, m, b, policy]
                        require(n == ref, f"TV15 mismatch on {d}, {m}, b={b}, {policy}: {n} vs {ref}")
                        cells.append(dict(date=d, model=m, budget=b, policy=policy, observed=n, published=ref,
                                          delta=n-ref, equal_to_cutoff=ties, equal_at_one=ones))
    require(len(cells) == len(expected), "Not all cells were checked")
    run = Path(run)
    run.mkdir(parents=True, exist_ok=True)
    output = run / "counts.csv"
    with output.open("w", newline="", encoding="utf-8") as stream:
        writer = csv.DictWriter(stream, fieldnames=list(cells[0]), lineterminator="\n")
        writer.writeheader()
        writer.writerows(cells)
    save(run / "thresholds.json", {m: {str(b): t for b, t in ts.items()} for m, ts in fixed.items()})
    save(run / "manifest_replay.json", dict(
        script=Path(__file__).name, script_sha256=sha(Path(__file__)),
        data={p.as_posix(): sha(ROOT / p) for p in INPUTS},
        output_sha256={p.name: sha(p) for p in (output, run / "thresholds.json")},
        checked_cells=len(cells), days=len(records), total_rows=sum(r["n"] for r in records.values()),
        history_blocks=HISTORY * CHUNK, update_blocks=CHUNK, grid=GRID))
    return output


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--run", type=Path, required=True)
    path = replay(parser.parse_args().run)
    print(f"TV15 compact replay passed for 2,520 cells. Counts saved to {path}")
