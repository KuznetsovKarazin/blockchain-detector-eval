"""
TV round 4, X9f (ii): audit of the Elliptic++ wallet protocols of X1.

Counts, per X1 protocol test set: rows, unique addresses, repeated
(address, step) pairs, positives by row and by unique address; and for the
first scored row of each positive test address whether it already has a
labelled illicit transaction (causal label). Recomputes the label audit of X1
("illicit addresses with no illicit transaction by their first row") by rows
and by unique addresses.

Usage: python scripts/tv13_wallet_audit.py --data data/raw/ellipticpp --run results/transactions/tv13_wallet_audit
"""

from __future__ import annotations

import argparse
import importlib.util
import sys
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
from bal.utils.repro import atomic_to_csv, dump_json, write_manifest

_spec = importlib.util.spec_from_file_location("tv1", ROOT / "scripts" / "tv1_wallet_causal.py")
TV1 = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(TV1)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--data", default="data/raw/ellipticpp")
    ap.add_argument("--run", default="results/transactions/tv13_wallet_audit")
    a = ap.parse_args()
    run = Path(a.run)
    run.mkdir(parents=True, exist_ok=True)
    data = Path(a.data)
    cf = TV1.causal_features(data)[["address", "step", "y_causal"]]
    life = pd.read_csv(data / "wallets_features_classes_combined.csv",
                       usecols=["address", "Time step", "class"]).rename(columns={"Time step": "step"})
    audit = {"wallet_rows": len(life),
             "wallet_duplicate_address_step_rows": int(life.duplicated(["address", "step"]).sum())}
    d = life.merge(cf, on=["address", "step"], how="inner")
    lab = d[d["class"] != 3].copy().reset_index(drop=True)
    lab["y"] = (lab["class"] == 1).astype(int)
    first = lab.groupby("address").step.transform("min")
    fr = lab[lab.step == first]
    audit.update({
        "labelled_rows": len(lab), "labelled_addresses": int(lab.address.nunique()),
        "labelled_duplicate_address_step_rows": int(lab.duplicated(["address", "step"]).sum()),
        "illicit_first_rows_without_illicit_tx": int(((fr.y == 1) & (fr.y_causal == 0)).sum()),
        "illicit_addresses_without_illicit_tx_at_first_step": int(
            fr[(fr.y == 1) & (fr.y_causal == 0)].address.nunique()),
        "illicit_addresses": int(lab[lab.y == 1].address.nunique()),
    })
    # protocols as in tv1 (same seeds and rules)
    ent = fr.drop_duplicates("address").reset_index(drop=True)
    rng_rows = np.random.default_rng(0).random(len(lab))
    rng_ent = np.random.default_rng(0).random(len(ent))
    seen_early = set(lab.address[lab.step <= 34])
    tests = {"P1_random_rows": (lab, rng_rows >= 0.85),
             "P1b_random_entity": (ent, rng_ent >= 0.85),
             "P2_temporal_rows": (lab, lab.step >= 35),
             "P3_temporal_entity": (ent, ent.step >= 35),
             "P5_temporal_rows_new_addresses": (lab, (lab.step >= 35) & ~lab.address.isin(seen_early))}
    rows = []
    for name, (D, te) in tests.items():
        T = D[np.asarray(te)]
        pos = T[T.y == 1]
        firstpos = pos.sort_values("step").drop_duplicates("address")
        rows.append({"protocol": name, "test_rows": len(T), "test_addresses": T.address.nunique(),
                     "repeated_address_step_rows": int(T.duplicated(["address", "step"]).sum()),
                     "rows_per_address": len(T) / T.address.nunique(),
                     "positive_rows": len(pos), "positive_addresses": pos.address.nunique(),
                     "positive_addresses_with_illicit_tx_at_first_test_row": int(firstpos.y_causal.sum())})
    R = pd.DataFrame(rows)
    atomic_to_csv(R, run / "protocol_audit.csv", index=False)
    dump_json(audit, run / "audit.json")
    write_manifest(run, script=Path(__file__).name, config=vars(a))
    print(audit, "\n", R.to_string(), flush=True)


if __name__ == "__main__":
    main()
