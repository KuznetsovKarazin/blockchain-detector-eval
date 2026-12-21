"""
TV round 4 (docs/PROTOCOLS_TV.md, fixed 2026-12-21 before its runs) on K4.

Uses the frozen seed-0 models and the full-day score caches of rounds 2-3
(`data/derived/k4_full/scores/`, rebuilt by scripts/tv11_full_days.py and
scripts/tv12_attack_days.py). Nothing is refitted except the models of the
t2025 split, which are rebuilt exactly as in tv12 to place the thresholds.

Subcommands (all write into --run):
    curves    X9a  matched-load curves: budgets 1..50, fixed_quiet_full vs
                   sequential_24h, 13 attack days and 98 window days
    resample  X9b  repeated draws of the two-stratum sample on the 14 X7 days
    ledger    X9c  block completeness of every fully processed X8 day (AWS blocks)
    broad     X9d  14 X8b windows against all DeFiHackLabs mainnet PoCs
    mapping   X9f  (i) K4 incident records -> linked / found transactions
    posthoc        queue scenario and two-window exclusion (chosen after results)

Usage:
    python scripts/tv13_round4.py curves --run results/kan/tv13_20261221
"""

from __future__ import annotations

import argparse
import json
import re
import sys
import tempfile
import urllib.request
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
sys.path.insert(0, str(ROOT / "scripts"))
import tv12_attack_days as T12

from bal.data import defi as D
from bal.utils.repro import atomic_to_csv, write_manifest

TV11, K4, FULL = T12.TV11, T12.K4, T12.FULL
MODELS, CHUNK, HISTORY = T12.MODELS, T12.CHUNK, T12.HISTORY
TV12_RUN = Path("results/kan/tv12_20261220")
GRID = (1, 2, 3, 5, 7, 10, 15, 20, 30, 50)
DHL = Path("data/raw/DeFiHackLabs")


# --------------------------------------------------------------------------- helpers
def seq_multi(blocks, s, start, budgets=GRID):
    """tv12 `sequential` for several budgets at once (blocks must be sorted).

    Threshold of a chunk = b-th highest score over the previous HISTORY blocks; the
    top max(budgets) scores of each history window are computed once.
    """
    K = max(budgets)
    al = {b: np.zeros(len(s), bool) for b in budgets}
    ok = np.zeros(len(s), bool)
    lo_block = blocks.min()
    for c0 in range(int(start), int(blocks.max()) + 1, CHUNK):
        h0, h1 = np.searchsorted(blocks, c0 - HISTORY), np.searchsorted(blocks, c0)
        r0, r1 = h1, np.searchsorted(blocks, c0 + CHUNK)
        hist = s[h0:h1]
        top = np.sort(np.partition(hist, -K)[-K:])[::-1] if len(hist) >= K else np.sort(hist)[::-1]
        for b in budgets:
            t = top[b - 1] if len(top) >= b else -np.inf
            al[b][r0:r1] = s[r0:r1] >= t
        ok[r0:r1] = (c0 - HISTORY) >= lo_block
    return al, ok


def windows():
    inv = pd.read_csv(TV12_RUN / "window_inventory.csv")
    inv = inv[inv.availability == "available"]
    out = []
    for w in inv.itertuples():
        hist = [str(d.date()) for d in pd.date_range(w.history_start_utc, w.history_end_utc)]
        ev = [str(d.date()) for d in pd.date_range(w.evaluation_start_utc, w.evaluation_end_utc)]
        out.append((w.window_id, hist, ev))
    return out


def load_scores(date):
    z = np.load(FULL / "scores" / f"{date}.npz", allow_pickle=True)
    return {k: z[k] for k in z.files}


# --------------------------------------------------------------------------- X9a
def cmd_curves(run):
    S = T12.Setup()
    thr = {}
    for name in MODELS:
        full24 = np.concatenate([S.scores(d)[name] for d in S.q24])
        for b in GRID:
            thr[name, b] = K4.budget_threshold(full24, np.ones(len(full24)), len(S.q24), b)[0]
    for name in MODELS:                                     # same thresholds as round 3
        for b in T12.BUDGETS:
            assert thr[name, b] == S.thr[name, b, "fixed_quiet_full"], (name, b)

    att_rows, load_rows = [], []
    att = S.df[S.te & (S.y == 1)]
    for a in att.itertuples():
        d, h = a.day, a.hash
        c = T12.concat([S.scores(x) for x in T12.prev_days(d)] + [S.scores(d, keep=(h,))])
        k = int(np.flatnonzero(c["hash"] == h)[0])
        today = c["day"] == 2
        start = int(c["block"][today].min())
        bg = today.copy()
        bg[k] = False
        for name in MODELS:
            al, ok = seq_multi(c["block"], c[name], start)
            assert ok[today].all()
            for b in GRID:
                att_rows.append({"date": d, "model": name, "budget": b, "policy": "fixed_quiet_full",
                                 "detected": bool(c[name][k] >= thr[name, b]),
                                 "other": int((c[name][bg] >= thr[name, b]).sum())})
                att_rows.append({"date": d, "model": name, "budget": b, "policy": "sequential_24h",
                                 "detected": bool(al[b][k]), "other": int(al[b][bg].sum())})
        print("attack", d, flush=True)
    A = pd.DataFrame(att_rows)
    atomic_to_csv(A, run / "curves_attacks.csv", index=False)

    for wid, hist, ev in windows():
        Z = [{k: v for k, v in load_scores(x).items() if k != "hash"} for x in hist + ev]
        c = T12.concat(Z)
        del Z
        nh = len(hist)
        start = int(c["block"][c["day"] == nh].min())
        for name in MODELS:
            al, ok = seq_multi(c["block"], c[name], start)
            for i, d in enumerate(ev, start=nh):
                m = c["day"] == i
                assert ok[m].all()
                for b in GRID:
                    load_rows.append({"window_id": wid, "date": d, "model": name, "budget": b,
                                      "policy": "fixed_quiet_full", "alarms": int((c[name][m] >= thr[name, b]).sum())})
                    load_rows.append({"window_id": wid, "date": d, "model": name, "budget": b,
                                      "policy": "sequential_24h", "alarms": int(al[b][m].sum())})
        del c
        print("window", wid, flush=True)
    L = pd.DataFrame(load_rows)
    atomic_to_csv(L, run / "curves_windows.csv", index=False)

    # check against round 3 at b = 1, 10
    old = pd.read_csv(TV12_RUN / "day_counts.csv").rename(columns={"date_utc": "date"})
    mm = old.merge(L, on=["window_id", "date", "model", "budget", "policy"])
    assert len(mm) == len(old) and (mm.alerts_full_day == mm.alarms).all(), "X8b counts not reproduced"
    olda = pd.read_csv(TV12_RUN / "attack_detection.csv")
    for pol in ("fixed_quiet_full", "sequential_24h"):
        x = olda[["date", "model", "budget", pol]].merge(A[A.policy == pol], on=["date", "model", "budget"])
        assert len(x) == len(olda) and (x[pol] == x.detected).all(), f"X8a detections not reproduced ({pol})"

    cur = (A.groupby(["model", "budget", "policy"]).agg(detected=("detected", "sum"), other_total=("other", "sum"))
           .reset_index())
    wl = L.groupby(["model", "budget", "policy"]).alarms.agg(window_mean="mean", window_max="max").reset_index()
    cur = cur.merge(wl, on=["model", "budget", "policy"])
    cur["other_per_attack_day"] = cur.other_total / A.date.nunique()
    atomic_to_csv(cur, run / "curves_summary.csv", index=False)

    pairs = []
    for name in MODELS:
        cf = cur[(cur.model == name) & (cur.policy == "fixed_quiet_full")].set_index("budget")
        cs = cur[(cur.model == name) & (cur.policy == "sequential_24h")].set_index("budget")
        for bf in GRID:
            bs = int((cs.window_mean - cf.window_mean[bf]).abs().idxmin())
            F = A[(A.model == name) & (A.budget == bf) & (A.policy == "fixed_quiet_full")].set_index("date").detected
            Q = A[(A.model == name) & (A.budget == bs) & (A.policy == "sequential_24h")].set_index("date").detected
            Q = Q.reindex(F.index)
            pairs.append({"model": name, "fixed_budget": bf, "sequential_budget": bs,
                          "fixed_window_mean": cf.window_mean[bf], "sequential_window_mean": cs.window_mean[bs],
                          "both": int((F & Q).sum()), "fixed_only": int((F & ~Q).sum()),
                          "sequential_only": int((~F & Q).sum()), "neither": int((~F & ~Q).sum()),
                          "fixed_other_total": int(cf.other_total[bf]), "sequential_other_total": int(cs.other_total[bs])})
    P = pd.DataFrame(pairs)
    atomic_to_csv(P, run / "matched_load_pairs.csv", index=False)
    print(P.to_string(), flush=True)


# --------------------------------------------------------------------------- X9b
def cmd_resample(run, draws=1000, n_sample=3000, seed=20261221):
    fd = pd.read_csv("results/kan/tv11_20261104/full_days.csv")
    fd = fd[(fd.part == "quiet_test") & fd.strategy.isin(["fixed_incident", "fixed_quiet"])]
    rng = np.random.default_rng(seed)
    per_day, totals = [], []
    S = None
    for d in sorted(fd.date.unique()):                     # X7 caches lost with the old machine: rescore
        if not (FULL / "scores" / f"{d}.npz").exists():
            S = S or T12.Setup()
            S.scores(d)
    for (name, b, strat), g in fd.groupby(["model", "budget", "strategy"]):
        sims = np.zeros((draws, len(g)))
        for j, r in enumerate(g.sort_values("date").itertuples()):
            z = load_scores(r.date)
            assert len(z["block"]) == r.n_tx
            al = z[name] >= r.threshold
            fa = int(al[z["flash"]].sum())
            nbg = int((~z["flash"]).sum())
            kbg = int(al[~z["flash"]].sum())
            assert fa + kbg == r.full_alarms, (r.date, name, b, strat)
            x = rng.hypergeometric(kbg, nbg - kbg, n_sample, size=draws) if kbg else np.zeros(draws)
            est = fa + x * nbg / n_sample
            sims[:, j] = est
            exact = r.full_alarms
            per_day.append({"model": name, "budget": b, "strategy": strat, "date": r.date, "exact": exact,
                            "flash_alarms": fa, "original_sample_estimate": r.sample_estimate,
                            "mean_estimate": est.mean(), "p05": np.quantile(est, .05), "p95": np.quantile(est, .95),
                            "p_wrong_pass": float((est <= b).mean()) if exact > b else np.nan,
                            "p_wrong_fail": float((est > b).mean()) if exact <= b else np.nan,
                            "p_over_exact": float((est > exact).mean()), "p_under_exact": float((est < exact).mean())})
        tot = sims.sum(1)
        ex = g.full_alarms.sum()
        totals.append({"model": name, "budget": b, "strategy": strat, "exact_total": int(ex),
                       "original_sample_total": float(g.sample_estimate.sum()),
                       "mean_total": tot.mean(), "relative_bias": tot.mean() / ex - 1 if ex else np.nan,
                       "p05_total": np.quantile(tot, .05), "p95_total": np.quantile(tot, .95),
                       "p_total_below_exact": float((tot < ex).mean()),
                       "p_total_below_half": float((tot < ex / 2).mean())})
    pdd = pd.DataFrame(per_day)
    atomic_to_csv(pdd, run / "resample_by_day.csv", index=False)
    T = pd.DataFrame(totals)
    over = pdd[pdd.exact > pdd.budget].groupby(["model", "budget", "strategy"]).agg(
        days_over=("date", "size"), mean_p_wrong_pass=("p_wrong_pass", "mean"),
        max_p_wrong_pass=("p_wrong_pass", "max")).reset_index()
    T = T.merge(over, on=["model", "budget", "strategy"], how="left")
    atomic_to_csv(T, run / "resample_summary.csv", index=False)
    print(T.round(3).to_string(), flush=True)


# --------------------------------------------------------------------------- X9c
def ledger_days():
    det = pd.read_csv(TV12_RUN / "attack_detection.csv")
    days = {}
    for d in sorted(det.date.unique()):
        for x in T12.prev_days(d):
            days[x] = "x8a_history"
        days[d] = "x8a_attack"
    for wid, hist, ev in windows():
        for x in hist:
            days[x] = "x8b_history"
        for x in ev:
            days[x] = "x8b_eval"
    return days


def aws_blocks(date):
    out = []
    with tempfile.TemporaryDirectory() as tmp:
        for k, url in enumerate(D.aws_files("blocks", date)):
            dst = Path(tmp) / f"b{k}.parquet"
            urllib.request.urlretrieve(url, dst)
            out.append(pd.read_parquet(dst, columns=["number", "transaction_count"]))
    return pd.concat(out).drop_duplicates("number").sort_values("number")


def cmd_ledger(run):
    rows = []
    prev_last = {}
    for date, role in sorted(ledger_days().items()):
        z = load_scores(date)
        blk = np.unique(z["block"])
        bl = aws_blocks(date)
        aws_set = set(bl.number)
        missing = bl[~bl.number.isin(blk)]
        rows.append({"date": date, "role": role, "n_scored": len(z["block"]),
                     "aws_blocks": len(bl), "aws_first": int(bl.number.min()), "aws_last": int(bl.number.max()),
                     "aws_contiguous": bool(bl.number.max() - bl.number.min() + 1 == len(bl)),
                     "aws_tx_total": int(bl.transaction_count.sum()),
                     "scored_blocks": len(blk), "scored_outside_aws_day": len(set(blk) - aws_set),
                     "missing_blocks": len(missing), "missing_blocks_with_tx": int((missing.transaction_count > 0).sum()),
                     "missing_tx": int(missing.transaction_count.sum()),
                     "max_tx_in_missing_block": int(missing.transaction_count.max()) if len(missing) else 0})
        prev_last[date] = int(bl.number.max())
        print("ledger", date, rows[-1]["missing_blocks_with_tx"], flush=True)
    L = pd.DataFrame(rows).sort_values("date")
    nxt = L.date.map(lambda d: str((pd.Timestamp(d) + pd.Timedelta(days=1)).date()))
    first = dict(zip(L.date, L.aws_first))
    L["next_day_continuous"] = [first[n] == prev_last[d] + 1 if n in first else None for d, n in zip(L.date, nxt)]
    atomic_to_csv(L, run / "ledger.csv", index=False)
    print(L.describe().T.to_string(), flush=True)


# --------------------------------------------------------------------------- X9d
ETH_FORK = re.compile(r'createSelectFork\(\s*"(mainnet|https?://[^"]*eth[^"]*)"', re.IGNORECASE)


def broad_incidents():
    heads = D._headings(DHL)
    out = []
    for sol in sorted(DHL.glob("src/test/*/*.sol")):
        rel = str(sol.relative_to(DHL))
        src = sol.read_text(errors="replace")
        if not ETH_FORK.search(src) and not re.search(r'"mainnet"', src):
            continue
        head = heads.get(rel, ("", set()))[0]
        hm = re.match(r"(\d{4})(\d{2})(\d{2})", head)
        if hm:
            out.append({"date": f"{hm.group(1)}-{hm.group(2)}-{hm.group(3)}", "poc": rel, "heading": head})
    return pd.DataFrame(out).drop_duplicates()


def cmd_broad(run):
    B = broad_incidents()
    narrow = {i.date for i in D.load_incidents(DHL, price_only=False)}
    B["in_primary_list"] = B.date.isin(narrow)
    atomic_to_csv(B, run / "broad_incidents.csv", index=False)
    dates = pd.to_datetime(B.date)
    rows = []
    for wid, hist, ev in windows():
        e = pd.to_datetime(ev)
        near = B[(dates >= e.min() - pd.Timedelta(days=3)) & (dates <= e.max() + pd.Timedelta(days=3))]
        rows.append({"window_id": wid, "broad_incidents_within_3d": len(near),
                     "pocs": ";".join(near.poc), "kept": len(near) == 0})
    W = pd.DataFrame(rows)
    atomic_to_csv(W, run / "broad_windows.csv", index=False)
    keep = set(W[W.kept].window_id)
    dc = pd.read_csv(TV12_RUN / "day_counts.csv")
    dc = dc[dc.window_id.isin(keep)]
    if len(dc):
        dc.to_csv(run / "day_counts_broad.csv", index=False)
        import tv12_window_summary as WS
        w = WS.per_window(dc)
        P = WS.pooled(w).merge(WS.transitions(dc), on=["model", "budget"])
        atomic_to_csv(P, run / "window_summary_broad.csv", index=False)
        print(P.round(2).to_string(), flush=True)
    print(f"{len(B)} broad mainnet PoCs ({(~B.in_primary_list).sum()} dates not in the primary list); "
          f"windows kept {len(keep)} / {len(W)}", flush=True)


# --------------------------------------------------------------------------- X9f (i)
def cmd_mapping(run):
    inc = pd.read_csv("results/kan/k4_20261024_204829/incidents.csv")
    df = pd.read_parquet("results/kan/k4_20261024_204829/features.parquet", columns=["day", "hash", "y"])
    pos = df[df.y == 1]
    rows = []
    for r in inc.itertuples():
        txs = r.txs.split(";")
        found = [h for h in txs if h in set(pos.hash)]
        days = sorted(set(pos[pos.hash.isin(found)].day))
        rows.append({"date": r.date, "name": r.name, "poc": r.poc, "linked": len(txs), "found": len(found),
                     "found_days": ";".join(days), "year": r.date[:4]})
    M = pd.DataFrame(rows)
    atomic_to_csv(M, run / "incident_mapping.csv", index=False)
    print(M.groupby("year")[["linked", "found"]].sum().assign(records=M.groupby("year").size(),
          records_found=M[M.found > 0].groupby("year").size()).to_string())
    print(M[(M.found != 1)].to_string(), flush=True)


# --------------------------------------------------------------------------- post hoc
def cmd_posthoc(run, b=10):
    dc = pd.read_csv(TV12_RUN / "day_counts.csv").sort_values(["window_id", "date_utc"])
    dc = dc[dc.budget == b]
    q_rows = []
    for (m, p, w), g in dc.groupby(["model", "policy", "window_id"]):
        q = 0
        for n in g.alerts_full_day:
            q = max(0, q + int(n) - b)
        q_rows.append({"model": m, "policy": p, "window_id": w, "backlog_end": q,
                       "excess": int((g.alerts_full_day - b).clip(lower=0).sum())})
    Q = pd.DataFrame(q_rows)
    atomic_to_csv(Q, run / "posthoc_queue_by_window.csv", index=False)
    qs = Q.groupby(["model", "policy"]).backlog_end.agg(
        windows_with_backlog=lambda x: int((x > 0).sum()), median="median", max="max", total="sum").reset_index()
    atomic_to_csv(qs, run / "posthoc_queue.csv", index=False)
    lg = Q[(Q.model == "lgbm") & (Q.policy == "fixed_quiet_full")].nlargest(2, "excess").window_id.tolist()
    rest = dc[~dc.window_id.isin(lg)]
    mae = rest.assign(dev=(rest.alerts_full_day - b).abs()).groupby(["model", "policy"]).dev.mean().unstack()
    mae.to_csv(run / "posthoc_without_two_windows.csv")
    (run / "posthoc_without_two_windows.json").write_text(json.dumps({"excluded_windows": lg}))
    print(qs.to_string(), "\nexcluded", lg, "\n", mae.round(2).to_string(), flush=True)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("cmd", choices=["curves", "resample", "ledger", "broad", "mapping", "posthoc"])
    ap.add_argument("--run", required=True)
    a = ap.parse_args()
    run = Path(a.run)
    run.mkdir(parents=True, exist_ok=True)
    {"curves": cmd_curves, "resample": cmd_resample, "ledger": cmd_ledger, "broad": cmd_broad,
     "mapping": cmd_mapping, "posthoc": cmd_posthoc}[a.cmd](run)
    write_manifest(run, script=Path(__file__).name, config=vars(a), name=f"manifest_{a.cmd}.json")


if __name__ == "__main__":
    main()
