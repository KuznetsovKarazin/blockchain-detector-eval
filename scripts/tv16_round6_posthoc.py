"""
Post hoc checks on round 6 (docs/PROTOCOLS_TV.md, note of 2026-12-21 after round 6).

None of these analyses was in the round-6 plan; all are reported as post hoc.

    tables   from the stored daily counts: the windows without the pilot week, overloaded days
             per calendar, per-window extremes of the X8b windows, capacity carried over from
             the 2025 windows for the X10b choices
    ties     sequential alarms that lie exactly at their threshold, and the overloaded days
             under a strict comparison (needs the score caches)

    python scripts/tv16_round6_posthoc.py tables --run results/kan/tv16_20261221
    python scripts/tv16_round6_posthoc.py ties   --run results/kan/tv16_20261221
"""

from __future__ import annotations

import argparse
import gc
import sys
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
sys.path.insert(0, str(ROOT / "scripts"))
import tv12_attack_days as T12
import tv13_round4 as T13
import tv15_new_windows as T15

from bal.utils.repro import atomic_to_csv, write_manifest

F, S, MODELS = T15.F, T15.S, T15.MODELS
R4 = Path("results/kan/tv13_20261221")
R6 = Path("results/kan/tv15_20261221")
PILOT_WINDOW, PILOT_DAY = "w20260928", "2026-09-28"
CHOICES = {"lgbm": (10, 7), "rf": (20, 7), "logreg": (1, 3)}   # X10b, chosen on 2025


def _measures(a, b):
    a = np.asarray(a)
    return {"days": len(a), "mae": float(np.abs(a - b).mean()), "days_over_b": int((a > b).sum()),
            "total": int(a.sum()), "max_day": int(a.max())}


def cmd_tables(run):
    new = pd.read_csv(R6 / "curves_windows.csv")
    old = pd.read_csv(R4 / "curves_windows.csv")

    # (1) later windows without the pilot week, and the pilot week without its pilot day
    rows = []
    for lab, sub in (("all_six", new), ("without_pilot_week", new[new.window_id != PILOT_WINDOW]),
                     ("pilot_week_without_pilot_day", new[(new.window_id == PILOT_WINDOW) & (new.date != PILOT_DAY)])):
        for b in (1, 10):
            for m in MODELS:
                x = sub[(sub.budget == b) & (sub.model == m)]
                r = {"subset": lab, "budget": b, "model": m}
                for pol, tag in ((F, "f"), (S, "s")):
                    for k, v in _measures(x[x.policy == pol].sort_values("date").alarms, b).items():
                        r[f"{k}_{tag}"] = v
                wm = x.groupby(["window_id", "policy"]).alarms.apply(lambda v, b=b: np.abs(v - b).mean()).unstack()
                r["windows"], r["windows_s_lower"] = len(wm), int((wm[S] < wm[F]).sum())
                rows.append(r)
    atomic_to_csv(pd.DataFrame(rows), run / "later_subsets.csv", index=False)

    # (2) overloaded days at b = 10 on the two calendars and their sum
    rows = []
    for lab, sub in (("x8b_98", old), ("later_42", new), ("sum_140", pd.concat([old, new]))):
        x = sub[sub.budget == 10]
        for m in MODELS:
            y = x[x.model == m]
            rows.append({"calendar": lab, "model": m, "days": int((y.policy == F).sum()),
                         "days_over_10_f": int((y[y.policy == F].alarms > 10).sum()),
                         "days_over_10_s": int((y[y.policy == S].alarms > 10).sum())})
    atomic_to_csv(pd.DataFrame(rows), run / "overload_by_calendar.csv", index=False)

    # (3) per-window MAE of F at b = 10 on all 20 windows (period means vs single windows)
    allw = pd.concat([old.assign(calendar="x8b"), new.assign(calendar="later")])
    x = allw[allw.budget == 10]
    pw = (x.groupby(["calendar", "window_id", "model", "policy"]).alarms
          .agg(mae=lambda v: float(np.abs(v - 10).mean()), days_over_b=lambda v: int((v > 10).sum()),
               end_backlog=lambda v: int(T15.queue(v.to_numpy(), 10)[-1])).reset_index())
    atomic_to_csv(pw, run / "per_window_b10.csv", index=False)

    # (4) capacity carried over from 2025 for the X10b choices
    rows = []
    for m, (bf, bs) in CHOICES.items():
        for pol, b in ((F, bf), (S, bs)):
            o = old[(old.model == m) & (old.policy == pol) & (old.budget == b) & (old.date.str[:4] == "2025")]
            n = new[(new.model == m) & (new.policy == pol) & (new.budget == b)]
            c25 = max(T15.cstar(g.sort_values("date").alarms.to_numpy()) for _, g in o.groupby("window_id"))
            ng = [g.sort_values("date").alarms.to_numpy() for _, g in n.groupby("window_id")]
            ends = [int(T15.queue(v, c25)[-1]) for v in ng]
            ends10 = [int(T15.queue(v, 10)[-1]) for v in ng]
            rows.append({"model": m, "policy": pol, "budget": b, "cstar_2025": c25,
                         "later_mean": float(n.alarms.mean()), "later_days_over_10": int((n.alarms > 10).sum()),
                         "later_weeks_backlog_at_cstar_2025": int(sum(e > 0 for e in ends)),
                         "later_weeks_backlog_at_10": int(sum(e > 0 for e in ends10)),
                         "later_max_end_backlog_at_10": int(max(ends10)),
                         "later_cstar": int(max(T15.cstar(v) for v in ng)), "later_max_day": int(n.alarms.max())})
    atomic_to_csv(pd.DataFrame(rows), run / "capacity_carryover.csv", index=False)
    for f in ("later_subsets", "overload_by_calendar", "capacity_carryover"):
        print(pd.read_csv(run / f"{f}.csv").round(2).to_string(), flush=True)
    print(pw[pw.policy == F].sort_values("mae", ascending=False).head(8).round(2).to_string(), flush=True)


def seq_with_threshold(blocks, s, start, b):
    """As T13.seq_multi for one budget, also returning each row's threshold."""
    t_row = np.full(len(s), np.nan)
    for c0 in range(int(start), int(blocks.max()) + 1, T13.CHUNK):
        h0, h1 = np.searchsorted(blocks, c0 - T13.HISTORY), np.searchsorted(blocks, c0)
        r1 = np.searchsorted(blocks, c0 + T13.CHUNK)
        hist = s[h0:h1]
        t = np.sort(np.partition(hist, -b)[-b:])[0] if len(hist) >= b else -np.inf
        t_row[h1:r1] = t
    return t_row


def cmd_ties(run, b=10):
    cal = T15.calendar()
    ref = pd.read_csv(R6 / "curves_windows.csv")
    rows = []
    for wid, g in cal.groupby("window_id"):
        hist = g[g.role == "history"].date.tolist()
        ev = g[g.role == "evaluation"].date.tolist()
        Z = [{k: v for k, v in T13.load_scores(x).items() if k != "hash"} for x in hist + ev]
        c = T12.concat(Z)
        del Z
        nh = len(hist)
        start = int(c["block"][c["day"] == nh].min())
        for m in MODELS:
            t = seq_with_threshold(c["block"], c[m], start, b)
            for i, d in enumerate(ev, start=nh):
                k = c["day"] == i
                s, tt = c[m][k], t[k]
                incl, strict = s >= tt, s > tt
                at = incl & (s == tt)
                n_ref = int(ref[(ref.date == d) & (ref.model == m) & (ref.budget == b) & (ref.policy == S)].alarms.iloc[0])
                assert int(incl.sum()) == n_ref, (d, m, int(incl.sum()), n_ref)
                rows.append({"window_id": wid, "date": d, "model": m, "alarms_inclusive": int(incl.sum()),
                             "alarms_strict": int(strict.sum()), "at_threshold": int(at.sum()),
                             "at_threshold_one": int((at & (tt == 1.0)).sum())})
        del c
        gc.collect()
        print("ties", wid, flush=True)
    T = pd.DataFrame(rows)
    atomic_to_csv(T, run / "ties_b10.csv", index=False)
    s = T.groupby("model").agg(alarms_inclusive=("alarms_inclusive", "sum"), at_threshold=("at_threshold", "sum"),
                               at_threshold_one=("at_threshold_one", "sum"),
                               days_over_b_inclusive=("alarms_inclusive", lambda v: int((v > b).sum())),
                               days_over_b_strict=("alarms_strict", lambda v: int((v > b).sum()))).reset_index()
    atomic_to_csv(s, run / "ties_summary.csv", index=False)
    print(s.to_string(), flush=True)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("cmd", choices=["tables", "ties"])
    ap.add_argument("--run", default="results/kan/tv16_20261221")
    a = ap.parse_args()
    run = Path(a.run)
    run.mkdir(parents=True, exist_ok=True)
    {"tables": cmd_tables, "ties": cmd_ties}[a.cmd](run)
    write_manifest(run, script=Path(__file__).name, config=vars(a), name=f"manifest_{a.cmd}.json")


if __name__ == "__main__":
    main()
