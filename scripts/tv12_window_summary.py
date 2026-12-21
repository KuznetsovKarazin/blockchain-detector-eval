"""Round 3, X8b: per-window and pooled workload summary of day_counts.csv.

Reads `day_counts.csv` of a tv12 run and writes `window_summary.csv` (per window,
model, budget, policy) and `window_summary_pooled.csv` (per model, budget, policy,
with the spread over windows). Reported as fixed in docs/PROTOCOLS_TV.md (round 3):
days above b and above 2b, mean absolute deviation from b, total excess above b and
shortfall below b, and the paired transitions between the two policies.
Descriptive only; models are not pooled.

Usage: python scripts/tv12_window_summary.py --run results/kan/tv12_20261220
"""
from __future__ import annotations

import argparse
from pathlib import Path

import pandas as pd

POLICIES = ("fixed_quiet_full", "sequential_24h")


def per_window(dc: pd.DataFrame) -> pd.DataFrame:
    d = dc.copy()
    b = d.budget
    a = d.alerts_full_day
    d["over_b"] = a > b
    d["over_2b"] = a > 2 * b
    d["abs_dev"] = (a - b).abs()
    d["excess"] = (a - b).clip(lower=0)
    d["shortfall"] = (b - a).clip(lower=0)
    g = d.groupby(["window_id", "model", "budget", "policy"])
    return g.agg(n_days=("date_utc", "size"), mean_alerts=("alerts_full_day", "mean"),
                 max_alerts=("alerts_full_day", "max"), days_over_b=("over_b", "sum"),
                 days_over_2b=("over_2b", "sum"), mae=("abs_dev", "mean"),
                 excess=("excess", "sum"), shortfall=("shortfall", "sum")).reset_index()


def transitions(dc: pd.DataFrame) -> pd.DataFrame:
    p = dc.pivot_table(index=["window_id", "date_utc", "model", "budget"], columns="policy",
                       values="alerts_full_day").reset_index()
    f, s, b = p[POLICIES[0]], p[POLICIES[1]], p.budget
    p["both"] = (f > b) & (s > b)
    p["fixed_only"] = (f > b) & (s <= b)
    p["sequential_only"] = (s > b) & (f <= b)
    p["neither"] = (f <= b) & (s <= b)
    return p.groupby(["model", "budget"])[["both", "fixed_only", "sequential_only", "neither"]].sum().reset_index()


def pooled(w: pd.DataFrame) -> pd.DataFrame:
    g = w.groupby(["model", "budget", "policy"])
    out = g.agg(n_windows=("window_id", "size"), n_days=("n_days", "sum"),
                days_over_b=("days_over_b", "sum"), days_over_2b=("days_over_2b", "sum"),
                excess=("excess", "sum"), shortfall=("shortfall", "sum"),
                max_alerts=("max_alerts", "max"),
                window_mae_min=("mae", "min"), window_mae_median=("mae", "median"),
                window_mae_max=("mae", "max")).reset_index()
    out["mean_alerts"] = (g.apply(lambda x: (x.mean_alerts * x.n_days).sum() / x.n_days.sum(),
                                  include_groups=False).values)
    out["mae"] = g.apply(lambda x: (x.mae * x.n_days).sum() / x.n_days.sum(), include_groups=False).values
    # windows in which the sequential rule has the lower / higher MAE than the fixed rule
    piv = w.pivot_table(index=["window_id", "model", "budget"], columns="policy", values="mae").reset_index()
    piv["d"] = piv[POLICIES[1]] - piv[POLICIES[0]]
    cmp_ = piv.groupby(["model", "budget"]).d.agg(windows_improved=lambda x: int((x < 0).sum()),
                                                   windows_worsened=lambda x: int((x > 0).sum())).reset_index()
    return out.merge(cmp_, on=["model", "budget"])


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--run", required=True)
    run = Path(ap.parse_args().run)
    dc = pd.read_csv(run / "day_counts.csv")
    seq = dc[dc.policy == "sequential_24h"]
    assert seq.history_verified.astype(str).eq("True").all(), "sequential history not verified"
    assert dc.groupby(["window_id", "date_utc"]).n_scored.nunique().eq(1).all(), "unequal denominators"
    w = per_window(dc)
    w.to_csv(run / "window_summary.csv", index=False)
    p = pooled(w).merge(transitions(dc), on=["model", "budget"])
    p.to_csv(run / "window_summary_pooled.csv", index=False)
    with pd.option_context("display.width", 200, "display.max_columns", 30):
        print(p.round(2).to_string(index=False))


if __name__ == "__main__":
    main()
