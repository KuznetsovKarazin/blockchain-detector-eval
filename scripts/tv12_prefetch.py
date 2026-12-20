"""Extract and featurise full days ahead of tv12 (same _extract as tv11), in a separate process pool.

    python scripts/tv12_prefetch.py {attacks|windows} [--run results/kan/tv12_<stamp>] [--workers 1]
"""
import argparse
import sys
from concurrent.futures import ProcessPoolExecutor
from multiprocessing import get_context
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
sys.path.insert(0, str(ROOT / "scripts"))
import tv11_full_days as TV11                                     # noqa: E402
from bal.data import defi as D                                    # noqa: E402


def todo(cmd, run):
    incs = D.load_incidents("data/raw/DeFiHackLabs", price_only=False)
    exclude = {t for i in incs for t in i.txs}
    out = []
    if cmd == "attacks":
        f = pd.read_parquet(Path(TV11.TV4.K4_RUN) / "features.parquet", columns=["day", "hash", "y"])
        att = f[(f.y == 1) & (f.day.str[:4].isin(["2025", "2026"]))]
        for a in att.itertuples():
            for k in (2, 1):
                out.append((str((pd.Timestamp(a.day) - pd.Timedelta(days=k)).date()), exclude))
            out.append((a.day, exclude - {a.hash}))
    else:
        inv = pd.read_csv(Path(run) / "window_inventory.csv")
        for w in inv[inv.availability == "available"].itertuples():
            for d in pd.date_range(w.history_start_utc, w.evaluation_end_utc):
                out.append((str(d.date()), exclude))
    return [(d, e) for d, e in out
            if not (TV11.FULL / d / "features.parquet").exists() and not (TV11.FULL / "scores" / f"{d}.npz").exists()]


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("cmd", choices=["attacks", "windows"])
    ap.add_argument("--run", default=None)
    ap.add_argument("--workers", type=int, default=1)
    a = ap.parse_args()
    jobs = todo(a.cmd, a.run)
    print(len(jobs), "days to extract", flush=True)
    with ProcessPoolExecutor(a.workers, mp_context=get_context("spawn"), max_tasks_per_child=1) as ex:
        futs = [ex.submit(TV11._extract, d, e) for d, e in jobs]
        for f in futs:
            f.result()


if __name__ == "__main__":
    main()
