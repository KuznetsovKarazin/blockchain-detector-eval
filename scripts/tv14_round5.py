"""
TV round 5 (docs/PROTOCOLS_TV.md, written 2026-12-21; exploratory, all data seen).

Works from the round-4 curves (`results/kan/tv13_20261221`) and, for X10d, from
the X7 full-day score caches (`data/derived/k4_full/scores/`). Nothing is refitted.

Subcommands (all write into --run):
    transfer  X10a  matched pairs formed on 2025 and evaluated on 2026, expanding
                    history, full 10 x 10 grid per model
    capacity  X10b  largest budget with mean load <= 10 per day, chosen on the past
    queue     X10c  review capacity c* per window, backlog, leave-one-window-out
    sampling  X10d  analytic hypergeometric risk of a wrong pass, I / Q / F thresholds
    attacks   X10e  attack-day sensitivity at b = 10

Usage:
    python scripts/tv14_round5.py transfer --run results/kan/tv14_20261221
"""

from __future__ import annotations

import argparse
import math
import sys
from pathlib import Path

import numpy as np
import pandas as pd
from scipy.stats import hypergeom

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from bal.utils.repro import atomic_to_csv, write_manifest

R4 = Path("results/kan/tv13_20261221")
X7 = Path("results/kan/tv11_20261104/full_days.csv")
SCORES = Path("data/derived/k4_full/scores")
GRID = (1, 2, 3, 5, 7, 10, 15, 20, 30, 50)
MODELS = ("lgbm", "rf", "logreg")
F, S = "fixed_quiet_full", "sequential_24h"
TOLS = (0.05, 0.10, 0.20)
GAP_DAYS = 3


# --------------------------------------------------------------------------- data
def load():
    w = pd.read_csv(R4 / "curves_windows.csv", parse_dates=["date"])
    a = pd.read_csv(R4 / "curves_attacks.csv", parse_dates=["date"])
    w["year"], a["year"] = w.date.dt.year, a.date.dt.year
    win = w.groupby("window_id").date.agg(["min", "max"]).rename(columns={"min": "start", "max": "end"})
    return w, a, win


def sums(w, ids):
    """Summed alarms per (model, policy, budget) over the windows in ids."""
    return w[w.window_id.isin(ids)].groupby(["model", "policy", "budget"]).alarms.sum()


def gap(a_s, a_f):
    return abs(a_s - a_f) / a_f if a_f else np.nan


def nearest(tot, model, bf):
    """X9a rule: sequential budget with the closest summed load, ties to the smaller b."""
    af = tot[model, F, bf]
    d = [(abs(tot[model, S, bs] - af), bs) for bs in GRID]
    return min(d)[1]


def outcome(a, dates, model, bf, bs):
    x = a[a.date.isin(dates) & (a.model == model)]
    fx = x[(x.policy == F) & (x.budget == bf)].set_index("date")
    sx = x[(x.policy == S) & (x.budget == bs)].set_index("date")
    fd, sd = fx.detected.astype(bool), sx.detected.reindex(fx.index).astype(bool)
    return {"fixed_detected": int(fd.sum()), "seq_detected": int(sd.sum()),
            "fixed_only": int((fd & ~sd).sum()), "seq_only": int((sd & ~fd).sum()),
            "fixed_other": int(fx.other.sum()), "seq_other": int(sx.other.reindex(fx.index).sum())}


def wtl(df):
    d = np.sign(df.seq_detected - df.fixed_detected)
    return f"{int((d > 0).sum())}/{int((d == 0).sum())}/{int((d < 0).sum())}"


# --------------------------------------------------------------------------- X10a
def cmd_transfer(run):
    w, a, win = load()
    y25 = win[win.start.dt.year == 2025].index.tolist()
    y26 = win[win.start.dt.year == 2026].index.tolist()
    all_ids = win.index.tolist()
    t25, t26, tall = sums(w, y25), sums(w, y26), sums(w, all_ids)
    att26 = sorted(a[a.year == 2026].date.unique())
    att_all = sorted(a.date.unique())

    # (0) X9a reproduced on all windows, (i) frozen 2025 pairs
    rows = []
    for case, calib, test, adates in (("x9a_all", tall, tall, att_all), ("frozen2025", t25, t26, att26)):
        for m in MODELS:
            for bf in GRID:
                bs = nearest(calib, m, bf)
                rows.append({"case": case, "model": m, "fixed_budget": bf, "seq_budget": bs,
                             "gap_calibration": gap(calib[m, S, bs], calib[m, F, bf]),
                             "gap_test": gap(test[m, S, bs], test[m, F, bf]),
                             "test_mean_fixed": test[m, F, bf] / (7 * (len(y26) if case == "frozen2025" else len(all_ids))),
                             "test_mean_seq": test[m, S, bs] / (7 * (len(y26) if case == "frozen2025" else len(all_ids))),
                             **outcome(a, adates, m, bf, bs)})
    P = pd.DataFrame(rows)
    x9a = pd.read_csv(R4 / "matched_load_pairs.csv")
    chk = P[P.case == "x9a_all"].merge(x9a, left_on=["model", "fixed_budget"], right_on=["model", "fixed_budget"])
    assert (chk.seq_budget == chk.sequential_budget).all() and (chk.seq_only == chk.sequential_only).all()
    atomic_to_csv(P, run / "transfer_pairs.csv", index=False)

    # (ii) expanding history: re-form pairs before each 2026 window / attack day
    exp_w, exp_a = [], []
    for m in MODELS:
        for bf in GRID:
            for wid in y26:
                hist = win[win.end + pd.Timedelta(days=GAP_DAYS) < win.loc[wid, "start"]].index.tolist()
                bs = nearest(sums(w, hist), m, bf)
                exp_w.append({"model": m, "fixed_budget": bf, "window_id": wid, "history_windows": len(hist),
                              "seq_budget": bs,
                              "fixed_alarms": int(w[(w.window_id == wid) & (w.model == m) & (w.policy == F)
                                                    & (w.budget == bf)].alarms.sum()),
                              "seq_alarms": int(w[(w.window_id == wid) & (w.model == m) & (w.policy == S)
                                                  & (w.budget == bs)].alarms.sum())})
            for d in att26:
                hist = win[win.end + pd.Timedelta(days=GAP_DAYS) < d].index.tolist()
                bs = nearest(sums(w, hist), m, bf)
                exp_a.append({"model": m, "fixed_budget": bf, "date": d.date(), "history_windows": len(hist),
                              "seq_budget": bs, **outcome(a, [d], m, bf, bs)})
    EW, EA = pd.DataFrame(exp_w), pd.DataFrame(exp_a)
    atomic_to_csv(EW, run / "transfer_expanding_windows.csv", index=False)
    atomic_to_csv(EA, run / "transfer_expanding_attacks.csv", index=False)
    eg = EW.groupby(["model", "fixed_budget"])[["fixed_alarms", "seq_alarms"]].sum()
    eg["gap"] = (eg.seq_alarms - eg.fixed_alarms).abs() / eg.fixed_alarms
    ea = EA.groupby(["model", "fixed_budget"])[["fixed_detected", "seq_detected", "fixed_other", "seq_other"]].sum()

    # (iii) full grid
    grid, loo = [], []
    for omit in [None] + all_ids:
        i25 = [i for i in y25 if i != omit]
        i26 = [i for i in y26 if i != omit]
        s25, s26 = sums(w, i25), sums(w, i26)
        for m in MODELS:
            for bf in GRID:
                for bs in GRID:
                    g1, g2 = gap(s25[m, S, bs], s25[m, F, bf]), gap(s26[m, S, bs], s26[m, F, bf])
                    r = {"omitted": omit or "none", "model": m, "fixed_budget": bf, "seq_budget": bs,
                         "gap_2025": g1, "gap_2026": g2, "gap_max": max(g1, g2)}
                    (grid if omit is None else loo).append(r)
    G, L = pd.DataFrame(grid), pd.DataFrame(loo)
    atomic_to_csv(G, run / "grid_pairs.csv", index=False)
    summ = []
    for tol in TOLS:
        for m in (*MODELS, "all"):
            g = G if m == "all" else G[G.model == m]
            summ.append({"tolerance": tol, "model": m, "pairs": len(g), "ok_2025": int((g.gap_2025 <= tol).sum()),
                         "ok_2026": int((g.gap_2026 <= tol).sum()), "ok_both": int((g.gap_max <= tol).sum()),
                         "min_gap_max": g.gap_max.min()})
    GS = pd.DataFrame(summ)
    atomic_to_csv(GS, run / "grid_summary.csv", index=False)
    lo = L.groupby("omitted").gap_max.apply(lambda s: int((s <= 0.10).sum()))
    atomic_to_csv(lo.rename("ok_both_10pct").reset_index(), run / "grid_leave_one_window_out.csv", index=False)

    # summary
    out = []
    for case in ("x9a_all", "frozen2025"):
        p = P[P.case == case]
        out.append({"case": case, "pairs": len(p), "median_gap_calibration": p.gap_calibration.median(),
                    "median_gap_test": p.gap_test.median(), "test_within_10pct": int((p.gap_test <= .10).sum()),
                    "calib_within_10pct": int((p.gap_calibration <= .10).sum()),
                    "both_within_10pct": int(((p.gap_calibration <= .10) & (p.gap_test <= .10)).sum()),
                    "seq_lower_load_test": int((p.test_mean_seq < p.test_mean_fixed).sum()),
                    "win_tie_loss": wtl(p),
                    "wins_with_more_other": int(((p.seq_detected > p.fixed_detected) & (p.seq_other > p.fixed_other)).sum())})
    out.append({"case": "expanding2026", "pairs": len(eg), "median_gap_test": eg.gap.median(),
                "test_within_10pct": int((eg.gap <= .10).sum()),
                "win_tie_loss": wtl(ea), "seq_lower_load_test": int((eg.seq_alarms < eg.fixed_alarms).sum())})
    for tol in TOLS:
        p = P[P.case == "x9a_all"]
        q = p[p.gap_calibration <= tol]
        out.append({"case": f"x9a_tol{int(tol*100)}", "pairs": len(q), "win_tie_loss": wtl(q),
                    "wins_with_more_other": int(((q.seq_detected > q.fixed_detected) & (q.seq_other > q.fixed_other)).sum())})
    O = pd.DataFrame(out)
    atomic_to_csv(O, run / "transfer_summary.csv", index=False)
    print(O.to_string(), "\n", GS[GS.model == "all"].to_string(), "\n", GS[GS.tolerance == .10].to_string(),
          "\nLOO ok_both 10%:", lo.min(), "-", lo.max(), "zero in", int((lo == 0).sum()), "of", len(lo), flush=True)


# --------------------------------------------------------------------------- X10b
def cmd_capacity(run, cap=10):
    w, a, win = load()
    y25 = win[win.start.dt.year == 2025].index.tolist()
    y26 = win[win.start.dt.year == 2026].index.tolist()
    att26 = sorted(a[a.year == 2026].date.unique())

    def choose(hist, m, pol):
        if not hist:
            return 1, True
        t = sums(w, hist)
        ok = [b for b in GRID if t[m, pol, b] / (7 * len(hist)) <= cap]
        return (max(ok), False) if ok else (1, True)

    rows, dec = [], []
    for scheme in ("nominal10", "chosen2025", "expanding"):
        for m in MODELS:
            for pol in (F, S):
                daily, att = [], []
                for wid in y26:
                    if scheme == "nominal10":
                        b, flag = 10, False
                    elif scheme == "chosen2025":
                        b, flag = choose(y25, m, pol)
                    else:
                        b, flag = choose(win[win.end + pd.Timedelta(days=GAP_DAYS) < win.loc[wid, "start"]].index.tolist(), m, pol)
                    dec.append({"scheme": scheme, "model": m, "policy": pol, "decision": wid, "budget": b, "infeasible": flag})
                    daily.append(w[(w.window_id == wid) & (w.model == m) & (w.policy == pol) & (w.budget == b)].alarms.values)
                for d in att26:
                    if scheme == "nominal10":
                        b, flag = 10, False
                    elif scheme == "chosen2025":
                        b, flag = choose(y25, m, pol)
                    else:
                        b, flag = choose(win[win.end + pd.Timedelta(days=GAP_DAYS) < d].index.tolist(), m, pol)
                    dec.append({"scheme": scheme, "model": m, "policy": pol, "decision": str(d.date()), "budget": b,
                                "infeasible": flag})
                    r = a[(a.date == d) & (a.model == m) & (a.policy == pol) & (a.budget == b)].iloc[0]
                    att.append((bool(r.detected), int(r.other)))
                x = np.concatenate(daily)
                rows.append({"scheme": scheme, "model": m, "policy": pol, "mean_2026": x.mean(),
                             "days_over_cap": int((x > cap).sum()), "days": len(x), "excess": int(np.clip(x - cap, 0, None).sum()),
                             "max_day": int(x.max()), "attacks": len(att), "detected": sum(t for t, _ in att),
                             "other_on_attack_days": sum(o for _, o in att)})
    R, Dd = pd.DataFrame(rows), pd.DataFrame(dec)
    atomic_to_csv(R, run / "capacity_summary.csv", index=False)
    atomic_to_csv(Dd, run / "capacity_decisions.csv", index=False)
    print(R.round(2).to_string(), "\n", Dd[Dd.scheme == "chosen2025"].drop_duplicates(["model", "policy"]).to_string(),
          "\ninfeasible:", Dd[Dd.infeasible].groupby(["scheme", "model", "policy"]).size().to_dict(), flush=True)


# --------------------------------------------------------------------------- X10c
def cstar(x):
    x = np.asarray(x)
    return max(math.ceil(x[s:].sum() / (len(x) - s)) for s in range(len(x)))


def queue(x, c):
    q, path = 0, []
    for v in x:
        q = max(0, q + v - c)
        path.append(q)
    return np.array(path)


def cmd_queue(run, b=10, cap=10):
    w, _, win = load()
    w = w[w.budget == b].sort_values("date")
    rows = []
    for (m, pol, wid), g in w.groupby(["model", "policy", "window_id"]):
        x = g.alarms.values
        qq = queue(x, cap)
        assert (cstar(x) == 0 or queue(x, cstar(x))[-1] == 0) and (cstar(x) <= 1 or queue(x, cstar(x) - 1)[-1] > 0)
        rows.append({"model": m, "policy": pol, "window_id": wid, "year": win.loc[wid, "start"].year,
                     "alarms": int(x.sum()), "cstar": cstar(x), "end_backlog": int(qq[-1]),
                     "max_backlog": int(qq.max()), "task_days": int(qq.sum()), "max_day": int(x.max())})
    W = pd.DataFrame(rows)
    atomic_to_csv(W, run / "queue_by_window.csv", index=False)
    out = []
    for (m, pol), g in W.groupby(["model", "policy"]):
        cs = np.sort(g.cstar.values)
        c25 = g[g.year == 2025].cstar.max()
        out.append({"model": m, "policy": pol, "weeks_backlog": int((g.end_backlog > 0).sum()),
                    "max_end_backlog": int(g.end_backlog.max()), "max_daily_backlog": int(g.max_backlog.max()),
                    "task_days": int(g.task_days.sum()), "cap_13_of_14": int(cs[12]), "cap_14_of_14": int(cs[13]),
                    "cap_all_2025": int(c25), "weeks_2026_cleared_with_cap2025": int((g[g.year == 2026].cstar <= c25).sum()),
                    "weeks_2026": int((g.year == 2026).sum())})
    Q = pd.DataFrame(out)
    atomic_to_csv(Q, run / "queue_summary.csv", index=False)
    # leave one window out: direction of MAE, total alarms, days > b
    lo = []
    wall = pd.read_csv(R4 / "curves_windows.csv")
    wall = wall[wall.budget == b]
    for omit in [None] + sorted(wall.window_id.unique()):
        x = wall[wall.window_id != omit] if omit else wall
        g = x.assign(dev=(x.alarms - b).abs(), over=(x.alarms > b)).groupby(["model", "policy"]).agg(
            mae=("dev", "mean"), total=("alarms", "sum"), over=("over", "sum")).unstack("policy")
        for m in MODELS:
            lo.append({"omitted": omit or "none", "model": m,
                       **{f"{k}_{p}": g.loc[m, (k, p)] for k in ("mae", "total", "over") for p in (F, S)}})
    LO = pd.DataFrame(lo)
    atomic_to_csv(LO, run / "leave_one_window_out.csv", index=False)
    chk = LO.assign(mae_down=LO[f"mae_{S}"] < LO[f"mae_{F}"], total_down=LO[f"total_{S}"] < LO[f"total_{F}"],
                    over_down=LO[f"over_{S}"] < LO[f"over_{F}"]).groupby("model")[["mae_down", "total_down", "over_down"]].agg(["min", "max"])
    print(Q.to_string(), "\n", chk.to_string(), flush=True)


# --------------------------------------------------------------------------- X10d
def certify_fraction(N, h, alpha=0.05):
    """Smallest n/N such that C(N-n, h)/C(N, h) <= alpha (zero hits, K = h)."""
    lo, hi = 0, N
    while lo < hi:
        n = (lo + hi) // 2
        p = math.exp(math.lgamma(N - n + 1) - math.lgamma(N - n - h + 1) - math.lgamma(N + 1) + math.lgamma(N - h + 1)) \
            if N - n >= h else 0.0
        if p <= alpha:
            hi = n
        else:
            lo = n + 1
    return lo / N


def cmd_sampling(run, ns=(3000, 30000, 100000)):
    fd = pd.read_csv(X7)
    fd = fd[(fd.part == "quiet_test") & fd.strategy.isin(["fixed_incident", "fixed_quiet", "fixed_quiet_full"])]
    rows = []
    for d in sorted(fd.date.unique()):
        z = np.load(SCORES / f"{d}.npz", allow_pickle=True)
        flash = z["flash"].astype(bool)
        for r in fd[fd.date == d].itertuples():
            al = z[r.model] >= r.threshold
            L, K, N = int(al[flash].sum()), int(al[~flash].sum()), int((~flash).sum())
            assert L + K == r.full_alarms and len(al) == r.n_tx
            row = {"date": d, "model": r.model, "budget": r.budget, "strategy": r.strategy, "L": L, "K": K, "N": N,
                   "exact": L + K, "over": L + K > r.budget}
            for n in ns:
                if L + K <= r.budget:
                    p = np.nan
                elif L > r.budget:
                    p = 0.0
                else:
                    p = float(hypergeom(N, K, n).cdf(math.floor((r.budget - L) * n / N)))
                row[f"p_wrong_pass_n{n}"] = p
            h = r.budget - L + 1
            row["certify_fraction"] = certify_fraction(N, h) if h > 0 else 0.0
            # stop at the (b+1)-th alarm: flash stratum scored first, background in random order
            n_flash = int(flash.sum())
            if h <= 0:
                rows_scored = n_flash
            elif K >= h:
                rows_scored = n_flash + h * (N + 1) / (K + 1)
            else:
                rows_scored = n_flash + N
            row["rows_scored_stop"] = rows_scored
            row["n_tx"] = r.n_tx
            rows.append(row)
    Dd = pd.DataFrame(rows)
    atomic_to_csv(Dd, run / "sampling_by_day.csv", index=False)
    g = Dd.groupby(["model", "budget", "strategy"])
    S_ = g.agg(days_over=("over", "sum"), exact_mean=("exact", "mean"),
               **{f"mean_p_wrong_pass_n{n}": (f"p_wrong_pass_n{n}", "mean") for n in ns},
               rows_scored=("rows_scored_stop", "sum"), n_tx=("n_tx", "sum")).reset_index()
    S_["share_scored_stop"] = S_.rows_scored / S_.n_tx
    x9b = pd.read_csv(R4 / "resample_summary.csv")
    chk = S_.merge(x9b, on=["model", "budget", "strategy"])
    assert (np.abs(chk.mean_p_wrong_pass_n3000.fillna(0) - chk.mean_p_wrong_pass.fillna(0)) < 0.03).all()
    atomic_to_csv(S_, run / "sampling_summary.csv", index=False)
    ex = Dd[(Dd.date == "2025-04-20") & (Dd.model == "lgbm") & (Dd.budget == 10)]
    print(S_.round(4).to_string(), "\n", ex.to_string(),
          "\ncertify (b=10, L=0):", Dd[(Dd.budget == 10) & (Dd.L == 0)].certify_fraction.agg(["min", "max"]).round(4).to_dict(),
          flush=True)


# --------------------------------------------------------------------------- X10e
def cmd_attacks(run, b=10):
    _, a, _ = load()
    x = a[a.budget == b].pivot_table(index=["model", "date"], columns="policy", values="other")
    rows = []
    for m in MODELS:
        t = x.loc[m]
        for d in [None] + list(t.index):
            u = t.drop(d) if d is not None else t
            rows.append({"model": m, "omitted": "none" if d is None else str(d.date()),
                         "fixed_other": u[F].sum(), "seq_other": u[S].sum(),
                         "reduction": 1 - u[S].sum() / u[F].sum()})
        for y in (2025, 2026):
            u = t[t.index.year == y]
            rows.append({"model": m, "omitted": f"only_{y}", "fixed_other": u[F].sum(), "seq_other": u[S].sum(),
                         "reduction": 1 - u[S].sum() / u[F].sum()})
        rows.append({"model": m, "omitted": "days_with_reduction", "fixed_other": int((t[S] < t[F]).sum()),
                     "seq_other": len(t)})
    R = pd.DataFrame(rows)
    atomic_to_csv(R, run / "attack_sensitivity.csv", index=False)
    never = a.groupby("date").detected.any()
    never10 = a[a.budget.isin([1, 10])].groupby("date").detected.any()
    print(R[~R.omitted.str.match(r"\d")].round(3).to_string(),
          "\nLOO reduction range:", R[R.omitted.str.match(r"\d")].groupby("model").reduction.agg(["min", "max"]).round(3).to_dict(),
          "\nnever detected b in {1,10}:", list(never10[~never10].index.date), "grid:", list(never[~never].index.date), flush=True)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("cmd", choices=["transfer", "capacity", "queue", "sampling", "attacks"])
    ap.add_argument("--run", required=True)
    a = ap.parse_args()
    run = Path(a.run)
    run.mkdir(parents=True, exist_ok=True)
    {"transfer": cmd_transfer, "capacity": cmd_capacity, "queue": cmd_queue,
     "sampling": cmd_sampling, "attacks": cmd_attacks}[a.cmd](run)
    write_manifest(run, script=Path(__file__).name, config=vars(a), name=f"manifest_{a.cmd}.json")


if __name__ == "__main__":
    main()
