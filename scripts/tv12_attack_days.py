"""
TV round 3 / X8  Paired detection on attack days and frozen workload on new windows
(docs/PROTOCOLS_TV.md, "Round 3").

attacks  Every test attack of the t2025 split (13 attacks, 2025-26) is placed in its fully
         processed day; the two previous days are processed in full as history. For the
         seed-0 models (logreg, RF, LightGBM) and budgets 1 and 10 per day, each attack is
         scored against the fixed thresholds (fixed_incident from the sampled 2024 incident
         days, fixed_quiet_full from the 8 fully processed 2024 quiet days) and against the
         sequential rule of tv11 (b-th highest score over the previous 7,200 blocks,
         updated every 300 blocks). Alarms of each rule on the attack day are counted too.
windows  The frozen comparison of fixed_quiet_full and sequential_24h on the pre-selected
         calendar windows of results/kan/tv12_*/window_inventory.csv (7 evaluation days,
         2 history days each).
check    Reproduces the tv11 counts of one quiet test day (default 2025-02-01).

    python scripts/tv12_attack_days.py {attacks|windows|check} --run results/kan/tv12_<stamp>

Full days and per-day score caches go to data/derived/k4_full/ as in tv11 (git-ignored);
finished days are skipped on a re-run.
"""

from __future__ import annotations

import argparse
import gc
import importlib.util
import json
import sys
import time
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from bal.data import defi as D                                    # noqa: E402
from bal.models.kan import kan_param_count                        # noqa: E402
from bal.utils.repro import atomic_to_csv, dump_json, set_seed, write_manifest   # noqa: E402


def _load(name, file):
    spec = importlib.util.spec_from_file_location(name, ROOT / "scripts" / file)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


sys.path.insert(0, str(ROOT / "scripts"))
import tv11_full_days as TV11                                     # noqa: E402  (importable: spawned extraction)
TV4, K4, FULL = TV11.TV4, TV11.K4, TV11.FULL
BUDGETS, MODELS, CHUNK, HISTORY = TV11.BUDGETS, TV11.MODELS, TV11.CHUNK, TV11.HISTORY
TV11_RUN = Path("results/kan/tv11_20261104")
EMPTY = Path("data/derived/k4_quiet_none")   # training and fixed_incident use incident days only


class Setup:
    def __init__(self):
        self.incs = D.load_incidents("data/raw/DeFiHackLabs", price_only=False)
        self.exclude = {t for i in self.incs for t in i.txs}
        df = TV4.load(Path(TV4.K4_RUN), EMPTY)
        self.df = df
        X = K4.transform(df)
        y = df.y.to_numpy()
        year = df.day.str[:4].to_numpy()
        tr_end, va_year, te_years = TV4.SPLITS["t2025"]
        tr = year <= tr_end
        va = year == va_year
        self.te = np.isin(year, te_years)
        h = max(1, round((kan_param_count([X.shape[1], 8, 1], 5) - 1) / (X.shape[1] + 2)))
        self.models, self.s = {}, {}
        for name in MODELS:
            set_seed(0)
            self.models[name] = K4.make(name, 0, h).fit(X[tr], y[tr])
            self.s[name] = np.asarray(self.models[name].predict_score(X), float)
        self.y = y
        q24 = [d for d in json.loads((TV11_RUN / "dates.json").read_text())["quiet_days"] if d[:4] == va_year]
        self.q24 = q24
        w = df.weight.to_numpy()
        neg = va & (y == 0)
        self.thr = {}
        for name in MODELS:
            full24 = np.concatenate([self.scores(d)[name] for d in q24])
            for b in BUDGETS:
                self.thr[name, b, "fixed_incident"] = K4.budget_threshold(
                    self.s[name][neg], w[neg], df.day[va].nunique(), b)[0]
                self.thr[name, b, "fixed_quiet_full"] = K4.budget_threshold(
                    full24, np.ones(len(full24)), len(q24), b)[0]

    def scores(self, date, keep=()):
        """Per-day score cache of tv11. `keep`: labelled attack hashes kept in the day (not excluded).

        Attack days are never quiet or window days, and no attack day is a history day of
        another attack, so one cache per date is unambiguous.
        """
        p = FULL / "scores" / f"{date}.npz"
        if p.exists():
            z = np.load(p, allow_pickle=True)
            z = {k: z[k] for k in z.files}
            if "hash" in z or not keep:
                return z
        (FULL / "scores").mkdir(parents=True, exist_ok=True)
        f = TV11.full_day(date, self.exclude - set(keep))
        Xf = K4.transform(f)
        z = {"block": f.block_number.to_numpy(), "flash": (f.stratum.to_numpy() == "flash"),
             "hash": f.hash.to_numpy().astype(str)}
        for name in MODELS:
            z[name] = np.asarray(self.models[name].predict_score(Xf), float)
        np.savez_compressed(p, **z)
        (FULL / date / "features.parquet").unlink(missing_ok=True)
        return z


def sequential(blocks, s, start, b):
    """tv11 rule: chunks of 300 blocks from `start`; threshold = b-th highest score of the previous 7,200 blocks.

    Returns the per-row alarm flag (False before `start`) and, per row, whether the
    history window of its chunk lies inside the processed blocks.
    """
    al = np.zeros(len(s), bool)
    hist_ok = np.zeros(len(s), bool)
    lo = blocks.min()
    for c0 in range(int(start), int(blocks.max()) + 1, CHUNK):
        hm = (blocks >= c0 - HISTORY) & (blocks < c0)
        hist = s[hm]
        t = np.sort(hist)[-b] if len(hist) >= b else -np.inf
        m = (blocks >= c0) & (blocks < c0 + CHUNK)
        al[m] = s[m] >= t
        hist_ok[m] = (c0 - HISTORY) >= lo
    return al, hist_ok


def concat(Z):
    blocks = np.concatenate([z["block"] for z in Z])
    o = np.argsort(blocks, kind="stable")
    out = {"block": blocks[o]}
    for k in ("flash", "hash", *MODELS):
        if k not in Z[0]:
            continue
        out[k] = np.concatenate([z[k] for z in Z])[o]
    out["day"] = np.concatenate([np.full(len(z["block"]), i) for i, z in enumerate(Z)])[o]
    return out


def prev_days(date, n=2):
    return [str((pd.Timestamp(date) - pd.Timedelta(days=k)).date()) for k in range(n, 0, -1)]


def cmd_check(S, run, date):
    old = pd.read_csv(TV11_RUN / "full_days.csv")
    old = old[(old.part == "quiet_test") & (old.date == date) & old.strategy.isin(["fixed_incident", "fixed_quiet_full"])]
    z = S.scores(date)
    rows = []
    for r in old.itertuples():
        new = int((z[r.model] >= S.thr[r.model, r.budget, r.strategy]).sum())
        rows.append({"date": date, "model": r.model, "budget": r.budget, "strategy": r.strategy,
                     "tv11_alarms": r.full_alarms, "tv12_alarms": new, "tv11_n_tx": r.n_tx, "tv12_n_tx": len(z["block"]),
                     "tv11_threshold": r.threshold, "tv12_threshold": S.thr[r.model, r.budget, r.strategy]})
    res = pd.DataFrame(rows)
    atomic_to_csv(res, run / f"check_{date}.csv", index=False)
    print(res.to_string(), flush=True)
    return bool((res.tv11_alarms == res.tv12_alarms).all() and (res.tv11_n_tx == res.tv12_n_tx).all())


def cmd_attacks(S, run):
    df, y = S.df, S.y
    att = df[S.te & (y == 1)].reset_index()
    inc_of = {t: i for i in S.incs for t in i.txs}
    rows, load, feat_rows = [], [], []
    for a in att.itertuples():
        d, h = a.day, a.hash
        Z = [S.scores(x) for x in prev_days(d)] + [S.scores(d, keep=(h,))]
        c = concat(Z)
        k = np.flatnonzero(c["hash"] == h)
        assert len(k) == 1, (d, h, len(k))
        k = int(k[0])
        start = int(c["block"][c["day"] == 2].min())
        inc = inc_of.get(h)
        for name in MODELS:
            s_full, s_samp = float(c[name][k]), float(S.s[name][a.index])
            feat_rows.append({"date": d, "hash": h, "model": name, "score_full_day": s_full,
                              "score_sample_run": s_samp, "abs_diff": abs(s_full - s_samp)})
            for b in BUDGETS:
                seq, hok = sequential(c["block"], c[name], start, b)
                today = c["day"] == 2
                bg = today & (np.arange(len(c["block"])) != k)
                r = {"date": d, "incident": inc.name if inc else "", "hash": h, "block": int(c["block"][k]),
                     "model": name, "budget": b, "score": s_full,
                     "fixed_incident": bool(s_full >= S.thr[name, b, "fixed_incident"]),
                     "fixed_quiet_full": bool(s_full >= S.thr[name, b, "fixed_quiet_full"]),
                     "sequential_24h": bool(seq[k]), "history_verified": bool(hok[k]),
                     "n_tx_day": int(today.sum()), "n_tx_history": int((~today).sum())}
                rows.append(r)
                for sname in ("fixed_incident", "fixed_quiet_full"):
                    load.append({"date": d, "model": name, "budget": b, "policy": sname,
                                 "alarms_other": int((c[name][bg] >= S.thr[name, b, sname]).sum()),
                                 "n_scored": int(today.sum())})
                load.append({"date": d, "model": name, "budget": b, "policy": "sequential_24h",
                             "alarms_other": int(seq[bg].sum()), "n_scored": int(today.sum()),
                             "history_verified": bool(hok[today].all())})
        print("attack", d, h[:10], flush=True)
    det = pd.DataFrame(rows)
    atomic_to_csv(det, run / "attack_detection.csv", index=False)
    atomic_to_csv(pd.DataFrame(load), run / "attack_day_workload.csv", index=False)
    atomic_to_csv(pd.DataFrame(feat_rows), run / "attack_score_check.csv", index=False)
    summ = []
    for (m, b), g in det.groupby(["model", "budget"]):
        for f in ("fixed_incident", "fixed_quiet_full"):
            F, Q = g[f].to_numpy(), g["sequential_24h"].to_numpy()
            summ.append({"model": m, "budget": b, "fixed": f, "attacks": len(g),
                         "both": int((F & Q).sum()), "fixed_only": int((F & ~Q).sum()),
                         "sequential_only": int((~F & Q).sum()), "neither": int((~F & ~Q).sum()),
                         "recall_fixed": float(F.mean()), "recall_sequential": float(Q.mean()),
                         "history_verified_all": bool(g.history_verified.all())})
    summ = pd.DataFrame(summ)
    atomic_to_csv(summ, run / "attack_detection_summary.csv", index=False)
    print(summ.to_string(), flush=True)


def cmd_windows(S, run):
    inv = pd.read_csv(run / "window_inventory.csv")
    rows = []
    for w in inv[inv.availability == "available"].itertuples():
        ev = [str(d.date()) for d in pd.date_range(w.evaluation_start_utc, w.evaluation_end_utc)]
        hist = [str(d.date()) for d in pd.date_range(w.history_start_utc, w.history_end_utc)]
        # Hashes are not needed for window counts; dropping them keeps nine days in memory.
        Z = [{k: v for k, v in S.scores(x).items() if k != "hash"} for x in hist + ev]
        c = concat(Z)
        del Z
        nh = len(hist)
        start = int(c["block"][c["day"] == nh].min())
        for name in MODELS:
            for b in BUDGETS:
                seq, hok = sequential(c["block"], c[name], start, b)
                for i, d in enumerate(ev, start=nh):
                    m = c["day"] == i
                    base = {"window_id": w.window_id, "date_utc": d, "model": name, "budget": b,
                            "n_scored": int(m.sum()), "coverage_complete": True, "no_known_incidents": True}
                    rows.append({**base, "policy": "fixed_quiet_full",
                                 "alerts_full_day": int((c[name][m] >= S.thr[name, b, "fixed_quiet_full"]).sum()),
                                 "history_verified": ""})
                    rows.append({**base, "policy": "sequential_24h", "alerts_full_day": int(seq[m].sum()),
                                 "history_verified": bool(hok[m].all())})
        print("window", w.window_id, flush=True)
        atomic_to_csv(pd.DataFrame(rows), run / "day_counts.csv", index=False)
        del c
        gc.collect()


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("cmd", choices=["attacks", "windows", "check"])
    ap.add_argument("--run", required=True)
    ap.add_argument("--date", default="2025-02-01")
    a = ap.parse_args()
    run = Path(a.run)
    run.mkdir(parents=True, exist_ok=True)
    EMPTY.mkdir(parents=True, exist_ok=True)
    S = Setup()
    dump_json({f"{m}|{b}|{s}": t for (m, b, s), t in S.thr.items()}, run / "thresholds.json")
    if a.cmd == "check":
        ok = cmd_check(S, run, a.date)
        print("reproduces tv11:", ok, flush=True)
    elif a.cmd == "attacks":
        cmd_attacks(S, run)
    else:
        cmd_windows(S, run)
    write_manifest(run, script=Path(__file__).name, config=vars(a),
                   data_files=[Path(TV4.K4_RUN) / "features.parquet"], extra={"split": "t2025", "cmd": a.cmd})


if __name__ == "__main__":
    main()
