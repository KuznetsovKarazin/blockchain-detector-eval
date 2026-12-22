"""Post hoc K4 workload checks from TV12–TV18 tables. Python standard library only."""

import argparse
import csv
import hashlib
import itertools
import json
import math
from collections import defaultdict
from datetime import date, timedelta
from pathlib import Path

MODELS = ("lgbm", "rf", "logreg")
RULES = {"F": "fixed_quiet_full", "S_7200": "sequential_24h"}
HISTORIES = ("S_3600", "S_7200", "S_10800")
B = 10
TV12 = Path("results/kan/tv12_20261220")
TV15 = Path("results/kan/tv15_20261222")
TV18 = Path("results/kan/tv18_20261222")


def require(ok, label):
    if not ok:
        raise ValueError(f"Inconsistent input: {label}")


def read(path):
    with path.open(encoding="utf-8", newline="") as stream:
        return list(csv.DictReader(stream))


def write(path, rows):
    with path.open("w", encoding="utf-8", newline="") as stream:
        out = csv.DictWriter(stream, fieldnames=list(rows[0]), lineterminator="\n")
        out.writeheader()
        for row in rows:
            out.writerow(
                {k: f"{v:.9f}" if isinstance(v, float) else v for k, v in row.items()}
            )


def index(rows, *columns):
    result = {tuple(r[k] for k in columns): r for r in rows}
    require(len(result) == len(rows), f"duplicate {columns}")
    return result


def verify_tv18(root):
    manifest = json.loads((root / TV18 / "manifest.json").read_text(encoding="utf-8"))
    for section, base, n in [("data", root, 5), ("output_sha256", root / TV18, 4)]:
        require(len(manifest[section]) == n, section)
        for name, digest in manifest[section].items():
            data = (base / name).read_bytes().replace(b"\r\n", b"\n")
            require(hashlib.sha256(data).hexdigest() == digest, name)


def load_windows(root):
    """Match both original policies, then check the full TV18 panel on those dates."""
    reference = {}
    calendar = defaultdict(set)
    for cal, path, day, count in [
        ("X8b", TV12 / "day_counts.csv", "date_utc", "alerts_full_day"),
        ("X11", TV15 / "curves_windows.csv", "date", "alarms"),
    ]:
        for r in read(root / path):
            if int(r["budget"]) != B:
                continue
            win = r["window_id"]
            key = (cal, win, r[day], r["model"], r["policy"])
            require(key not in reference, key)
            reference[key] = int(r[count])
            calendar[cal, win].add(r[day])
    require(len(reference) == 840, "TV12/15 baseline coverage")
    for cal, n in [("X8b", 14), ("X11", 6)]:
        require(sum(c == cal for c, _ in calendar) == n, cal)
    require(len(set.union(*calendar.values())) == 140, "distinct dates")
    for (_, win), dates in calendar.items():
        first = date.fromisoformat(min(dates))
        require(win == first.strftime("w%Y%m%d"), win)
        require(
            dates == {(first + timedelta(days=i)).isoformat() for i in range(7)}, win
        )

    threshold = index(read(root / TV18 / "f_thresholds.csv"), "model", "variant")
    omitted = sorted({v for _, v in threshold} - {"all"})
    require(
        len(omitted) == 8
        and set(threshold) == set(itertools.product(MODELS, ["all"] + omitted)),
        "F grid",
    )
    fixed = ["F"] + [f"F_without_{d}" for d in omitted]
    daily = index(
        read(root / TV18 / "daily.csv"),
        "calendar",
        "window_id",
        "date",
        "model",
        "policy",
    )
    require(len(daily) == 5040, "TV18 coverage")
    windows = {}
    for (cal, win), dates in sorted(calendar.items()):
        for model in MODELS:
            series = {}
            for policy in [*fixed, *HISTORIES]:
                values = []
                for d in sorted(dates):
                    count = int(daily[cal, win, d, model, policy]["alarms"])
                    require(count >= 0, "negative count")
                    if policy in RULES:
                        key = (cal, win, d, model, RULES[policy])
                        require(reference.pop(key) == count, key)
                    values.append(count)
                series[policy] = values
            windows[cal, model, win] = series
    require(not reference, "unmatched counts")
    return windows, fixed


def weekly_robustness(windows, fixed):
    """Compare all 27 pairs using integer sums of absolute errors before rounding."""
    weekly = []
    grouped = defaultdict(list)
    for (cal, model, win), series in sorted(windows.items()):
        err = {name: sum(abs(x - B) for x in days) for name, days in series.items()}
        best = min(err[p] for p in fixed)
        worst = max(err[p] for p in HISTORIES)
        gaps = [err[f] - err[s] for f in fixed for s in HISTORIES]
        row = {
            "calendar": cal,
            "model": model,
            "window_id": win,
            "best_fixed_mae": best / 7,
            "worst_sequential_mae": worst / 7,
            "min_gap": (best - worst) / 7,
            "all_27_lower": best > worst,
            "pairs_lower": sum(g > 0 for g in gaps),
            "pairs_tied": gaps.count(0),
        }
        row.update({f"mae_{k}": v / 7 for k, v in err.items()})
        weekly.append(row)
        grouped[cal, model].append(row)
    summary = []
    for (cal, model), group in sorted(grouped.items()):
        summary.append(
            {
                "calendar": cal,
                "model": model,
                "weeks": len(group),
                "weeks_all_27_lower": sum(r["all_27_lower"] for r in group),
                "min_gap": min(r["min_gap"] for r in group),
                "weeks_primary_lower": sum(r["mae_S_7200"] < r["mae_F"] for r in group),
            }
        )
    return weekly, summary


def queue(load, capacity):
    remaining = peak = 0
    for new in load:
        remaining = max(0, remaining + new - capacity)
        peak = max(peak, remaining)
    return remaining, peak


def capacity(load):
    # Every suffix must fit into its remaining service days. Verify minimality directly.
    c = max(math.ceil(sum(load[i:]) / (len(load) - i)) for i in range(len(load)))
    require(
        queue(load, c)[0] == 0 and (c == 0 or queue(load, c - 1)[0] > 0), "capacity"
    )
    return c


def sensitivity(root, windows):
    published = index(read(root / TV18 / "summary.csv"), "calendar", "model", "policy")
    groups = defaultdict(list)
    for (cal, model, _), series in windows.items():
        for policy, load in series.items():
            groups[cal, model, policy].append(load)

    rows = []
    for (cal, model, policy), weeks in sorted(groups.items()):
        days = list(itertools.chain.from_iterable(weeks))
        end, peak = zip(*(queue(w, B) for w in weeks))
        measures = {
            "days": len(days),
            "mean_alarms": sum(days) / len(days),
            "mae": sum(abs(a - B) for a in days) / len(days),
            "days_over_b": sum(a > B for a in days),
            "days_over_2b": sum(a > 2 * B for a in days),
            "max_day": max(days),
            "weeks_open_end": sum(q > 0 for q in end),
            "max_end_backlog": max(end),
            "max_peak_backlog": max(peak),
        }
        ref = published.pop((cal, model, policy))
        for name, value in measures.items():
            require(
                math.isclose(float(ref[name]), value, rel_tol=0, abs_tol=1e-12),
                (cal, model, policy, name),
            )
        capacities = sorted(capacity(w) for w in weeks)
        base = sum(map(sum, groups[cal, model, "F"]))
        rows.append(
            dict(
                calendar=cal,
                model=model,
                policy=policy,
                **measures,
                change_vs_F_pct=100 * (sum(days) - base) / base,
                capacity_all=capacities[-1],
                capacity_13_of_14=capacities[12] if cal == "X8b" else "",
            )
        )
    require(not published and len(rows) == 72, "TV18 summary")
    return rows


def attack_days(root):
    def at_budget(path):
        return [r for r in read(root / path) if int(r["budget"]) == B]

    target = index(at_budget(TV12 / "attack_detection.csv"), "date", "model")
    other = index(
        at_budget(TV12 / "attack_day_workload.csv"), "date", "model", "policy"
    )
    priority = index(
        read(root / TV18 / "priority_attack_days.csv"), "date", "model", "policy"
    )
    dates = sorted({d for d, _ in target})
    require(
        len(dates) == 13 and len(target) == 39 and len(priority) == 78, "attack panel"
    )
    comparisons, balances = [], []
    for model in MODELS:
        require(target["2025-07-24", model]["incident"] == "EmptySetReserve", "S1 date")
        flagged, counts = {}, {}
        for rule, policy in RULES.items():
            flagged[rule] = {d for d in dates if target[d, model][policy] == "True"}
            counts[rule] = {
                d: int(other[d, model, policy]["alarms_other"]) for d in dates
            }
            incoming = new = reviewed = deferred = 0
            delayed = []
            for d in dates:
                row = priority[d, model, rule]
                alerted = d in flagged[rule]
                n = counts[rule][d] + int(alerted)
                pending = int(row["pending_day"])
                require(
                    row["attack_alerted"] == str(alerted)
                    and int(row["alerts_day"]) == n,
                    (d, rule),
                )
                require(
                    pending >= n and int(row["deferred_end"]) == max(pending - B, 0),
                    (d, rule),
                )
                rank = float(row["attack_rank_in_queue"] or 0)
                require(
                    (alerted and 1 <= rank <= pending and rank.is_integer())
                    or (not alerted and rank == 0),
                    (d, rule, "rank"),
                )
                require(
                    row["attack_reviewed_same_day"] == str(alerted and rank <= B),
                    (d, rule),
                )
                if rank > B:
                    delayed.append(d)
                incoming += pending - n
                new += n
                reviewed += min(B, pending)
                deferred += max(0, pending - B)
            balances.append(
                {
                    "model": model,
                    "policy": rule,
                    "days": len(dates),
                    "new_alerts": new,
                    "carry_in": incoming,
                    "reviewed": reviewed,
                    "deferred_end": deferred,
                    "attacks_flagged": len(flagged[rule]),
                    "reviewed_same_day": len(flagged[rule]) - len(delayed),
                    "flagged_unreviewed_dates": "|".join(delayed),
                }
            )

        for drop in ["", *dates]:
            keep = [d for d in dates if d != drop]
            f, s = [flagged[p].intersection(keep) for p in RULES]
            a, b = [sum(counts[p][d] for d in keep) for p in RULES]
            comparisons.append(
                {
                    "model": model,
                    "omitted_date": drop,
                    "attacks": len(keep),
                    "F_flagged": len(f),
                    "S_flagged": len(s),
                    "same_set": f == s,
                    "F_only": len(f - s),
                    "S_only": len(s - f),
                    "F_other": a,
                    "S_other": b,
                    "other_delta": b - a,
                    "other_change_pct": 100 * (b - a) / a,
                    "days_fewer_other": sum(
                        counts["S_7200"][d] < counts["F"][d] for d in keep
                    ),
                }
            )
    return comparisons, balances


def sampling(root):
    keys = ("model", "budget", "strategy")
    draws = index(read(root / "results/kan/tv13_20261221/resample_summary.csv"), *keys)
    exact = index(read(root / "results/kan/tv14_20261221/sampling_summary.csv"), *keys)
    require(len(draws) == 12, "X9b")
    rows = []
    for key, sample in sorted(draws.items()):
        analytic = exact[key]
        require(
            sample["days_over"] == analytic["days_over"]
            and math.isclose(
                int(sample["exact_total"]) / 14, float(analytic["exact_mean"])
            ),
            key,
        )
        a = float(sample["mean_p_wrong_pass"])
        b = float(analytic["mean_p_wrong_pass_n3000"])
        rows.append(
            dict(
                zip(keys, key),
                days_over=sample["days_over"],
                X9b_empirical=a,
                X10d_exact=b,
                empirical_minus_exact=a - b,
            )
        )
    return rows


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, default=Path.cwd(), help="repository root")
    parser.add_argument(
        "--output", type=Path, required=True, help="directory for six CSV files"
    )
    args = parser.parse_args()
    verify_tv18(args.root)
    windows, fixed = load_windows(args.root)
    weekly, summary = weekly_robustness(windows, fixed)
    sensitivity_rows = sensitivity(args.root, windows)
    attack_rows, queues = attack_days(args.root)
    rates = sampling(args.root)
    args.output.mkdir(parents=True, exist_ok=True)
    for name, rows in [
        ("weekly_robustness", weekly),
        ("robustness_summary", summary),
        ("sensitivity", sensitivity_rows),
        ("attack_exclusions", attack_rows),
        ("priority_balance", queues),
        ("sampling_check", rates),
    ]:
        write(args.output / f"{name}.csv", rows)
        print(f"{name}: {len(rows)} rows")


if __name__ == "__main__":
    main()
