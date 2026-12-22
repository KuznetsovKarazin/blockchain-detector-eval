"""
Post hoc sensitivity checks for the full-day audit (added 2026-12-22, after all results were known).

None of these analyses was in a round plan. All are descriptive and change no decision rule.
They reuse the seed-0 score caches of rounds 3 and 6 and the thresholds of TV12/TV15.

    calibration  F refitted on seven of the eight 2024 reference days (eight variants), at b = 10
    history      the sequential rule with 3,600 and 10,800 instead of 7,200 history blocks, the per-history
                 budget scaled so that it still targets ten alerts per 7,200 blocks (5 and 15)
    queue        peak and end-of-week backlog at a capacity of ten per day (F and S, b = 10)
    priority     the 13 attack days: alerts of F and S at b = 10 reviewed at ten per day,
                 highest score first, with backlog carried from the two history days

Calendars: the 14 incident-screened weeks of X8b and the six later weeks of X11.

    python scripts/tv18_review_sensitivity.py --scores data/derived/k4_full/scores \
        --run results/kan/tv18_20261222
"""

from __future__ import annotations

import argparse
import gc
import json
import sys
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
sys.path.insert(0, str(ROOT / "scripts"))
import k4_defi_kan as K4
import tv12_attack_days as T12
import tv13_round4 as T13
import tv15_new_windows as T15

from bal.utils.repro import atomic_to_csv, sha256_file, write_manifest

MODELS = ("logreg", "rf", "lgbm")
B, CAP, CHUNK = 10, 10, 300
HISTORIES = {3600: 5, 7200: 10, 10800: 15}   # history blocks: budget scaled to b per 7,200 blocks
TV12_RUN = Path("results/kan/tv12_20261220")
TV15_RUN = Path("results/kan/tv15_20261222")


def load(scores: Path, date: str, keys=("block", *MODELS)):
    with np.load(scores / f"{date}.npz", allow_pickle=False) as z:
        return {k: z[k] for k in keys}


def concat(Z):
    blocks = np.concatenate([z["block"] for z in Z])
    o = np.argsort(blocks, kind="stable")
    out = {"block": blocks[o],
           "day": np.concatenate([np.full(len(z["block"]), i) for i, z in enumerate(Z)])[o]}
    for m in MODELS:
        out[m] = np.concatenate([z[m] for z in Z])[o]
    return out


def seq_alarm(blocks, s, start, history, b=B):
    """Sequential rule of TV11 with a variable history length (inclusive comparison)."""
    al = np.zeros(len(s), bool)
    if int(start) - history < blocks[0]:
        raise ValueError("history longer than the processed blocks")
    for c0 in range(int(start), int(blocks.max()) + 1, CHUNK):
        h0, h1 = np.searchsorted(blocks, c0 - history), np.searchsorted(blocks, c0)
        r1 = np.searchsorted(blocks, c0 + CHUNK)
        hist = s[h0:h1]
        pos = hist[hist > 0]
        if len(pos) >= b:
            hist = pos
        t = np.partition(hist, -b)[-b] if len(hist) >= b else -np.inf
        al[h1:r1] = s[h1:r1] >= t
    return al


def calendars():
    out = [("X8b", w, h, e) for w, h, e in T13.windows()]
    cal = pd.read_csv(TV15_RUN / "calendar.csv")
    for wid, g in cal.groupby("window_id"):
        out.append(("X11", wid, g[g.role == "history"].date.tolist(), g[g.role == "evaluation"].date.tolist()))
    return out


def f_thresholds(scores):
    """Original F and its eight leave-one-day-out variants (b = 10)."""
    days = T15.calibration_dates()
    top = {d: load(scores, d) for d in days}
    k = 8 * B + 1
    thr = {}
    for m in MODELS:
        for drop in [None, *days]:
            keep = [d for d in days if d != drop]
            v = np.concatenate([np.sort(top[d][m])[-k:] for d in keep])
            thr[m, drop or "all"] = K4.budget_threshold(v, np.ones(len(v)), len(keep), B)[0]
    saved = json.loads((TV12_RUN / "thresholds.json").read_text())
    for m in MODELS:
        if thr[m, "all"] != saved[f"{m}|{B}|fixed_quiet_full"]:
            raise ValueError(f"{m}: F differs from TV12")
    return thr, days


def queue(x, c=CAP):
    q, out = 0, []
    for v in x:
        q = max(0, q + v - c)
        out.append(q)
    return np.array(out)


def cmd_windows(scores, thr, cal_days):
    rows = []
    for cal, wid, hist, ev in calendars():
        Z = [load(scores, d) for d in hist + ev]
        c = concat(Z)
        del Z
        nh = len(hist)
        start = int(c["block"][c["day"] == nh].min())
        for m in MODELS:
            seq = {h: seq_alarm(c["block"], c[m], start, h, hb) for h, hb in HISTORIES.items()}
            for i, d in enumerate(ev, start=nh):
                sel = c["day"] == i
                s = c[m][sel]
                for variant in ["all", *cal_days]:
                    rows.append({"calendar": cal, "window_id": wid, "date": d, "model": m,
                                 "policy": "F" if variant == "all" else f"F_without_{variant}",
                                 "alarms": int((s >= thr[m, variant]).sum())})
                for h in HISTORIES:
                    rows.append({"calendar": cal, "window_id": wid, "date": d, "model": m,
                                 "policy": f"S_{h}", "alarms": int(seq[h][sel].sum())})
        del c
        gc.collect()
        print("window", cal, wid, flush=True)
    return pd.DataFrame(rows)


def check_against_published(W):
    """F and S_7200 must equal the published daily counts."""
    old8 = pd.read_csv(TV12_RUN / "day_counts.csv")
    old8 = old8[old8.budget == B].rename(columns={"date_utc": "date", "alerts_full_day": "alarms"})
    old8["policy"] = old8.policy.map({"fixed_quiet_full": "F", "sequential_24h": "S_7200"})
    old11 = pd.read_csv(TV15_RUN / "curves_windows.csv")
    old11 = old11[old11.budget == B].copy()
    old11["policy"] = old11.policy.map({T15.F: "F", T15.S: "S_7200"})
    old = pd.concat([old8[["date", "model", "policy", "alarms"]], old11[["date", "model", "policy", "alarms"]]])
    new = W[W.policy.isin(["F", "S_7200"])][["date", "model", "policy", "alarms"]]
    m = new.merge(old, on=["date", "model", "policy"], suffixes=("", "_published"), validate="1:1")
    if len(m) != len(new) or not (m.alarms == m.alarms_published).all():
        raise ValueError("replay differs from the published counts")
    return len(m)


def summarize(W):
    rows = []
    for (cal, m, p), g in W.groupby(["calendar", "model", "policy"]):
        a = g.alarms.to_numpy()
        peak, end = [], []
        for _, w in g.groupby("window_id"):
            q = queue(w.alarms.to_numpy())
            peak.append(int(q.max()))
            end.append(int(q[-1]))
        rows.append({"calendar": cal, "model": m, "policy": p, "days": len(a),
                     "mean_alarms": a.mean(), "mae": np.abs(a - B).mean(),
                     "days_over_b": int((a > B).sum()), "days_over_2b": int((a > 2 * B).sum()),
                     "max_day": int(a.max()), "weeks_open_end": int(sum(e > 0 for e in end)),
                     "max_end_backlog": max(end), "max_peak_backlog": max(peak)})
    return pd.DataFrame(rows)


def cmd_priority(scores, thr):
    """Attack days: priority review at CAP per day, backlog from the two history days."""
    det = pd.read_csv(TV12_RUN / "attack_detection.csv")
    det = det[det.budget == B]
    rows = []
    for d, g in det.groupby("date"):
        h = g.hash.iloc[0]
        Z = [load(scores, x) for x in T12.prev_days(d)]
        za = load(scores, d, keys=("block", "hash", *MODELS))
        k = np.flatnonzero(za.pop("hash") == h)
        if len(k) != 1:
            raise ValueError(f"{d}: attack not found once")
        flag = np.zeros(len(za["block"]), bool)
        flag[k] = True
        za["attack"] = flag
        Z.append(za)
        blocks = np.concatenate([z["block"] for z in Z])
        o = np.argsort(blocks, kind="stable")
        day = np.concatenate([np.full(len(z["block"]), i) for i, z in enumerate(Z)])[o]
        att = np.concatenate([z.get("attack", np.zeros(len(z["block"]), bool)) for z in Z])[o]
        blocks = blocks[o]
        # The queue starts empty at the start of the previous day; S needs 7,200 blocks of history.
        start = max(int(blocks[day == 1].min()), int(blocks[day == 0].min()) + 7200)
        for m in MODELS:
            s = np.concatenate([z[m] for z in Z])[o]
            live = (day >= 1) & (blocks >= start)
            s2 = seq_alarm(blocks, s, int(blocks[day == 2].min()), 7200)   # TV12 chunk grid on the attack day
            s1 = seq_alarm(blocks, s, start, 7200)
            pol = {"F": (s >= thr[m, "all"]) & live, "S_7200": np.where(day == 2, s2, s1 & live)}
            ref = g[g.model == m].iloc[0]
            if (bool(pol["F"][att]) != bool(ref.fixed_quiet_full)
                    or bool(pol["S_7200"][att]) != bool(ref.sequential_24h)):
                raise ValueError(f"{d} {m}: attack flag differs from TV12")
            for p, al in pol.items():
                backlog = np.empty(0)
                backlog_att = np.empty(0, bool)
                res = {}
                for i in (1, 2):
                    sel = al & (day == i)
                    pend = np.r_[backlog, s[sel]]
                    pend_att = np.r_[backlog_att, att[sel]]
                    order = np.argsort(-pend, kind="stable")
                    done, rest = order[:CAP], order[CAP:]
                    if i == 2:
                        res = {"alerts_day": int(sel.sum()), "pending_day": len(pend),
                               "deferred_end": len(rest), "attack_alerted": bool(pend_att.any()),
                               "attack_reviewed_same_day": bool(pend_att[done].any()),
                               "attack_rank_in_queue": int(np.flatnonzero(pend_att[order])[0]) + 1
                               if pend_att.any() else None}
                    backlog, backlog_att = pend[rest], pend_att[rest]
                rows.append({"date": d, "model": m, "policy": p, **res})
        del Z, za
        gc.collect()
        print("attack day", d, flush=True)
    return pd.DataFrame(rows)


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--scores", type=Path, default=Path("data/derived/k4_full/scores"))
    ap.add_argument("--run", type=Path, default=Path("results/kan/tv18_20261222"))
    a = ap.parse_args()
    a.run.mkdir(parents=True, exist_ok=True)
    thr, cal_days = f_thresholds(a.scores)
    atomic_to_csv(pd.DataFrame([{"model": m, "variant": v, "threshold": t} for (m, v), t in thr.items()]),
                  a.run / "f_thresholds.csv", index=False)
    W = cmd_windows(a.scores, thr, cal_days)
    n = check_against_published(W)
    atomic_to_csv(W, a.run / "daily.csv", index=False)
    summ = summarize(W)
    atomic_to_csv(summ, a.run / "summary.csv", index=False)
    P = cmd_priority(a.scores, thr)
    atomic_to_csv(P, a.run / "priority_attack_days.csv", index=False)
    print(summ.to_string(), flush=True)
    print(P.groupby(["model", "policy"])[["attack_alerted", "attack_reviewed_same_day", "deferred_end"]].sum())
    dates = sorted(set(W.date) | set(cal_days))
    outputs = ["f_thresholds.csv", "daily.csv", "summary.csv", "priority_attack_days.csv"]
    write_manifest(a.run, script=Path(__file__).name, config={k: str(v) for k, v in vars(a).items()},
                   data_files=[TV12_RUN / "thresholds.json", TV12_RUN / "day_counts.csv",
                               TV12_RUN / "attack_detection.csv", TV15_RUN / "curves_windows.csv",
                               TV15_RUN / "calendar.csv"],
                   extra={"checked_against_published_rows": n, "score_dates": len(dates),
                          "output_sha256": {p: sha256_file(a.run / p) for p in outputs}})


if __name__ == "__main__":
    main()
