"""
TV round 6 (docs/PROTOCOLS_TV.md). The calendar preceded the pilot. Fixed counts
for 28 Sep were available when the plan was recorded, before the remaining runs.

Six new seven-day windows (Sep-Dec 2026) on the continued X8b grid, frozen seed-0 models
and thresholds of rounds 3-5.

    extract   score the 54 dates into data/derived/k4_full/scores/ (as in tv12; skipped if present)
              --part i/n splits the dates between processes. Run ALL n parts before analyze.
    analyze   X11a-X11b from 54 score caches and either 8 calibration caches or --thresholds
    traffic   X11c only (needs the X8b n_scored counts)
    incidents sensitivity: windows passing the X8b filter (+-3 days) with the repository list
              and with an updated DeFiHackLabs checkout (--dhl, default /tmp/dhl_new)

    python scripts/tv15_new_windows.py extract
    python scripts/tv15_new_windows.py analyze --run /tmp/tv15
    python scripts/tv15_new_windows.py traffic --run /tmp/tv15

The extract step also prepares the eight 2024 calibration caches via TV12.
For an offline replay, omit extract and pass --scores DIR to analyze. Reuse
an earlier run's thresholds.json with --thresholds if only the 54 dates are available.
"""

from __future__ import annotations

import argparse
import gc
import json
import math
import sys
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
sys.path.insert(0, str(ROOT / "scripts"))
import tv12_attack_days as T12
import tv13_round4 as T13

from bal.utils.repro import atomic_to_csv, atomic_write_text, sha256_file, write_manifest

K4 = T12.K4
K4_D = T13.D
MODELS, GRID = T12.MODELS, T13.GRID
SCORES = T12.FULL / "scores"
FIRST_START = pd.Timestamp("2026-09-28")
N_WINDOWS = 6
R4 = Path("results/kan/tv13_20261221")
R5 = Path("results/kan/tv14_20261221")
F, S = "fixed_quiet_full", "sequential_24h"


def calendar():
    rows = []
    for k in range(N_WINDOWS):
        st = FIRST_START + pd.Timedelta(days=14 * k)
        wid = f"w{st:%Y%m%d}"
        for d in (st - pd.Timedelta(days=2), st - pd.Timedelta(days=1)):
            rows.append({"window_id": wid, "date": str(d.date()), "role": "history"})
        for i in range(7):
            rows.append({"window_id": wid, "date": str((st + pd.Timedelta(days=i)).date()), "role": "evaluation"})
    return pd.DataFrame(rows)


def part_dates(part):
    dates = sorted(calendar().date.unique())
    try:
        i, n = map(int, part.split("/"))
        if not 0 <= i < n <= len(dates):
            raise ValueError
    except ValueError:
        raise ValueError(f"--part must be i/n with 0 <= i < n <= {len(dates)}") from None
    return dates[i::n]


def cmd_extract(part):
    dates = part_dates(part)
    S_ = T12.Setup()
    for d in dates:
        z = S_.scores(d)
        print("scored", d, len(z["block"]), flush=True)
        del z
        gc.collect()


def load_scores(date, scores=SCORES):
    """Read only arrays used in the audit. Some TV12 caches also contain hashes."""
    path = scores / f"{date}.npz"
    receipt = path.with_suffix(".json")
    if receipt.is_file():
        meta = json.loads(receipt.read_text())
        if meta["date"] != date or meta["npz_sha256"] != sha256_file(path):
            raise ValueError(f"{path}: score receipt mismatch")
    with np.load(path, allow_pickle=False) as z:
        a = {k: z[k] for k in ("block", "flash", *MODELS)}
    block = a["block"]
    if (block.ndim != 1 or not block.size or block.dtype.kind not in "iu" or
            any(v.shape != block.shape for v in a.values()) or
            a["flash"].dtype.kind not in "biu" or not 0 <= a["flash"].min() <= a["flash"].max() <= 1 or
            any(a[m].dtype.kind != "f" or not 0 <= a[m].min() <= a[m].max() <= 1 for m in MODELS)):
        raise ValueError(f"{path}: invalid or incomplete score vectors")
    return a


def calibration_dates():
    quiet = json.loads((T12.TV11_RUN / "dates.json").read_text())["quiet_days"]
    q24 = [d for d in quiet if d.startswith("2024-")]
    if len(set(q24)) != 8 or len(q24) != 8:
        raise ValueError("Expected eight distinct 2024 reference days")
    return q24


def calibration_thresholds(days):
    """Original TV4 cutoff on unit-weight rows. Only the highest 8*50+1 scores
    can influence it. The extra row makes the first inadmissible tie group visible."""
    n = len(days)
    k = n * max(GRID) + 1
    thr = {}
    for m in MODELS:
        v = np.concatenate([day[m] for day in days])
        if len(v) > k:
            v.partition(-k)
            v = v[-k:]
        for b in GRID:
            thr[m, b] = K4.budget_threshold(v, np.ones(len(v)), n, b)[0]
    return thr


def thresholds(scores=SCORES, threshold_file=None):
    if threshold_file is None:
        thr = calibration_thresholds([load_scores(d, scores) for d in calibration_dates()])
    else:
        raw = json.loads(threshold_file.read_text())
        thr = {(m, b): float(raw[m][str(b)]) for m in MODELS for b in GRID}
    old = pd.read_csv(T12.TV11_RUN / "full_days.csv", float_precision="round_trip")
    old = old[(old.part == "quiet_test") & (old.strategy == F)]
    for m in MODELS:
        v = np.array([thr[m, b] for b in GRID])
        if not np.isfinite(v).all() or (np.diff(v) > 0).any():
            raise ValueError(f"{m}: expected finite, nonincreasing thresholds")
        for b in T12.BUDGETS:
            expected = old[(old.model == m) & (old.budget == b)].threshold.unique()
            if len(expected) != 1 or thr[m, b] != expected[0]:
                raise ValueError(f"{m} at {b}: fixed threshold differs from TV11")
    return thr


def cstar(x):
    x = np.asarray(x)
    return max(math.ceil(x[s:].sum() / (len(x) - s)) for s in range(len(x)))


def queue(x, c):
    q, out = 0, []
    for v in x:
        q = max(0, q + v - c)
        out.append(q)
    return np.array(out)


def cmd_analyze(run, scores=SCORES, threshold_file=None):
    cal = calendar()
    dates = cal.date.tolist() + (calibration_dates() if threshold_file is None else [])
    caches = [scores / f"{d}.npz" for d in dates]
    missing = [p.stem for p in caches if not p.is_file()]
    if missing:
        raise FileNotFoundError(f"Missing score caches in {scores}: {missing}")
    thr = thresholds(scores, threshold_file)
    saved = run / "thresholds.json"
    if threshold_file is None or saved.resolve() != threshold_file.resolve():
        raw = {m: {str(b): float(thr[m, b]) for b in GRID} for m in sorted(MODELS)}
        atomic_write_text(saved, json.dumps(raw, indent=2) + "\n")
    atomic_to_csv(cal, run / "calendar.csv", index=False)
    rows, days = [], []
    for wid, g in cal.groupby("window_id"):
        hist = g[g.role == "history"].date.tolist()
        ev = g[g.role == "evaluation"].date.tolist()
        Z = [load_scores(x, scores) for x in hist + ev]
        for d, z in zip(hist + ev, Z):
            days.append({"window_id": wid, "date": d, "n_scored": len(z["block"]), "n_flash": int(z["flash"].sum())})
        c = T12.concat(Z)
        del Z
        nh = len(hist)
        start = int(c["block"][c["day"] == nh].min())
        for name in MODELS:
            al, ok = T13.seq_multi(c["block"], c[name], start)
            for i, d in enumerate(ev, start=nh):
                m = c["day"] == i
                if not ok[m].all():
                    raise ValueError(f"{d}: insufficient history for the sequential rule")
                for b in GRID:
                    rows.append({"window_id": wid, "date": d, "model": name, "budget": b, "policy": F,
                                 "alarms": int((c[name][m] >= thr[name, b]).sum())})
                    rows.append({"window_id": wid, "date": d, "model": name, "budget": b, "policy": S,
                                 "alarms": int(al[b][m].sum())})
        del c
        gc.collect()
        print("window", wid, flush=True)
    W = pd.DataFrame(rows)
    atomic_to_csv(W, run / "curves_windows.csv", index=False)
    atomic_to_csv(pd.DataFrame(days), run / "days.csv", index=False)
    summarize(run, W)
    return [*caches, R5 / "transfer_pairs.csv", T12.TV11_RUN / "full_days.csv",
            threshold_file if threshold_file is not None else T12.TV11_RUN / "dates.json"]


def summarize(run, W):
    # X11a
    out, paired, qrows = [], [], []
    for b in (1, 10):
        x = W[W.budget == b].sort_values("date")
        for (m, pol), g in x.groupby(["model", "policy"]):
            a = g.alarms.to_numpy()
            out.append({"budget": b, "model": m, "policy": pol, "days": len(a), "total": int(a.sum()),
                        "mae": float(np.abs(a - b).mean()), "days_over_b": int((a > b).sum()),
                        "days_over_2b": int((a > 2 * b).sum()), "excess": int(np.clip(a - b, 0, None).sum()),
                        "shortfall": int(np.clip(b - a, 0, None).sum()), "max_day": int(a.max())})
            for wid, h in g.groupby("window_id"):
                v = h.alarms.to_numpy()
                qq = queue(v, b)
                qrows.append({"budget": b, "model": m, "policy": pol, "window_id": wid,
                              "mae": float(np.abs(v - b).mean()), "cstar": cstar(v), "end_backlog": int(qq[-1]),
                              "max_backlog": int(qq.max()), "alarms": int(v.sum())})
    A, Q = pd.DataFrame(out), pd.DataFrame(qrows)
    atomic_to_csv(A, run / "summary.csv", index=False)
    atomic_to_csv(Q, run / "by_window.csv", index=False)
    for (b, m), g in Q.groupby(["budget", "model"]):
        f = g[g.policy == F].set_index("window_id")
        s = g[g.policy == S].set_index("window_id")
        d = s.mae - f.mae
        paired.append({"budget": b, "model": m, "mean_mae_diff_s_minus_f": d.mean(), "windows_s_lower": int((d < 0).sum()),
                       "windows": len(d), "weeks_backlog_f": int((f.end_backlog > 0).sum()),
                       "weeks_backlog_s": int((s.end_backlog > 0).sum()), "max_end_backlog_f": int(f.end_backlog.max()),
                       "max_end_backlog_s": int(s.end_backlog.max()), "max_backlog_f": int(f.max_backlog.max()),
                       "max_backlog_s": int(s.max_backlog.max()), "cstar_max_f": int(f.cstar.max()),
                       "cstar_max_s": int(s.cstar.max())})
    P = pd.DataFrame(paired)
    atomic_to_csv(P, run / "paired.csv", index=False)

    # X11b
    pairs = pd.read_csv(R5 / "transfer_pairs.csv")
    pairs = pairs[pairs.case == "frozen2025"]
    tot = W.groupby(["model", "policy", "budget"]).alarms.sum()
    tr = []
    for r in pairs.itertuples():
        af, as_ = tot[r.model, F, r.fixed_budget], tot[r.model, S, r.seq_budget]
        tr.append({"model": r.model, "fixed_budget": r.fixed_budget, "seq_budget": r.seq_budget,
                   "gap_2025": r.gap_calibration, "gap_2026_old": r.gap_test,
                   "gap_new": abs(as_ - af) / af if af else np.nan, "mean_f_new": af / 42, "mean_s_new": as_ / 42})
    T = pd.DataFrame(tr)
    atomic_to_csv(T, run / "transfer_pairs_new.csv", index=False)
    ts = {"pairs": len(T), "undefined": int(T.gap_new.isna().sum()), "median_gap_new": T.gap_new.median(),
          **{f"within_{int(t*100)}": int((T.gap_new <= t).sum()) for t in (0.05, 0.10, 0.20)},
          "within_10_of_15_calibrated": int(((T.gap_2025 <= .10) & (T.gap_new <= .10)).sum()),
          "seq_lower": int((T.mean_s_new < T.mean_f_new).sum())}
    choices = {"lgbm": (10, 7), "rf": (20, 7), "logreg": (1, 3)}
    cap = []
    for m, (bf, bs) in choices.items():
        for pol, b in ((F, bf), (S, bs)):
            a = W[(W.model == m) & (W.policy == pol) & (W.budget == b)].alarms.to_numpy()
            cap.append({"model": m, "policy": pol, "budget": b, "mean": a.mean(), "days_over_10": int((a > 10).sum()),
                        "excess_10": int(np.clip(a - 10, 0, None).sum()), "max_day": int(a.max())})
    C = pd.DataFrame(cap)
    atomic_to_csv(C, run / "capacity_new.csv", index=False)
    pd.Series(ts).to_csv(run / "transfer_summary_new.csv")
    print(A.round(2).to_string(), "\n", P.round(2).to_string(), "\n", ts, "\n", C.round(2).to_string(), flush=True)


def cmd_traffic(run):
    days = pd.read_csv(run / "days.csv")
    W = pd.read_csv(run / "curves_windows.csv")
    old = pd.read_csv(Path("results/kan/tv12_20261220") / "day_counts.csv")
    old = old[(old.model == "lgbm") & (old.budget == 10) & (old.policy == F)][["date_utc", "n_scored"]]
    old["year"] = old.date_utc.str[:4]
    ow = pd.read_csv(R4 / "curves_windows.csv")
    rows = []
    for lab, n, sub in (("x8b_2025", old[old.year == "2025"], ow[ow.date.str[:4] == "2025"]),
                        ("x8b_2026", old[old.year == "2026"], ow[ow.date.str[:4] == "2026"]),
                        ("new_weeks", days[days.date.isin(W.date.unique())].rename(columns={"date": "date_utc"}), W)):
        for m in MODELS:
            for pol, b in ((F, 10), (S, 10)):
                a = sub[(sub.model == m) & (sub.policy == pol) & (sub.budget == b)].alarms
                rows.append({"period": lab, "model": m, "policy": pol, "budget": b, "tx_per_day": n.n_scored.mean(),
                             "alarms_per_day": a.mean(), "alarms_per_million": 1e6 * a.sum() / n.n_scored.sum()})
    R = pd.DataFrame(rows)
    atomic_to_csv(R, run / "traffic.csv", index=False)
    print(R.round(2).to_string(), flush=True)


def _commit(path):
    import subprocess
    try:
        return subprocess.run(["git", "-C", str(path), "log", "-1", "--format=%H %cI"],
                              capture_output=True, text=True, check=True).stdout.strip()
    except (OSError, subprocess.CalledProcessError):
        return ""


def cmd_incidents(run, dhl):
    cal = calendar()
    rows, lists = [], []
    for lab, path in (("repository", Path("data/raw/DeFiHackLabs")), ("updated", Path(dhl))):
        inc = K4_D.load_incidents(path, price_only=False)
        dates = pd.to_datetime(sorted({i.date for i in inc}))
        lists.append({"list": lab, "commit": _commit(path), "entries": len(inc), "dates": len(dates)})
        for wid, g in cal[cal.role == "evaluation"].groupby("window_id"):
            e = pd.to_datetime(g.date)
            near = dates[(dates >= e.min() - pd.Timedelta(days=3)) & (dates <= e.max() + pd.Timedelta(days=3))]
            rows.append({"list": lab, "window_id": wid, "incident_dates_within_3d": ";".join(str(d.date()) for d in near),
                         "kept": len(near) == 0})
    L, R = pd.DataFrame(lists), pd.DataFrame(rows)
    atomic_to_csv(L, run / "incident_lists.csv", index=False)
    atomic_to_csv(R, run / "incident_windows.csv", index=False)
    print(L.to_string(), "\n", R.to_string(), flush=True)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("cmd", choices=["extract", "analyze", "traffic", "incidents"])
    ap.add_argument("--run", default="results/kan/tv15_20261221")
    ap.add_argument("--part", default="0/1", help="extract only: execute all parts, e.g. 0/2 and 1/2")
    ap.add_argument("--scores", type=Path, help="analyze only: directory of daily .npz files")
    ap.add_argument("--thresholds", type=Path, help="analyze only: saved fixed thresholds instead of 2024 caches")
    ap.add_argument("--dhl", default="/tmp/dhl_new")
    a = ap.parse_args()
    if a.cmd != "analyze" and (a.scores is not None or a.thresholds is not None):
        ap.error("--scores and --thresholds require analyze")
    if a.cmd != "extract" and a.part != "0/1":
        ap.error("--part requires extract")
    run = Path(a.run)
    if a.cmd == "extract":
        cmd_extract(a.part)
        return
    run.mkdir(parents=True, exist_ok=True)
    files = []
    if a.cmd == "incidents":
        cmd_incidents(run, a.dhl)
    elif a.cmd == "analyze":
        a.scores = a.scores or SCORES
        files = cmd_analyze(run, a.scores, a.thresholds)
    else:
        cmd_traffic(run)
        files = [run / "days.csv", run / "curves_windows.csv", R4 / "curves_windows.csv",
                 Path("results/kan/tv12_20261220/day_counts.csv")]
    write_manifest(run, script=Path(__file__).name, config=vars(a), data_files=files,
                   name=f"manifest_{a.cmd}.json")


if __name__ == "__main__":
    main()
