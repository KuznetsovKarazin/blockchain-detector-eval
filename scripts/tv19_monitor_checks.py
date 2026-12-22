"""TV19. Offline post hoc checks for K4 sample composition and the EM control.

Run from the repository root with requirements-tv.txt. Only --output is written.
The input features, ranks and resampling draws are fixed, with no retraining.
"""

from __future__ import annotations

import argparse
from pathlib import Path

import numpy as np
import pandas as pd
from scipy.stats import spearmanr

K4 = Path("results/kan/k4_20261024_204829/features.parquet")
TV4 = Path("results/kan/tv4_20261031_005129/monitors_by_day.csv")
TV8 = Path("results/transactions/tv8_20261103_222347")
TRAIN_END = {"t2024": 2022, "t2025": 2023, "t2026": 2024}
LOG_COLS = [
    "n_flash",
    "flash_to_pool",
    "n_pools",
    "n_contracts",
    "n_logs",
    "n_tokens",
    "gas_used",
    "nonce",
    "value_eth",
    "max_price_move",
    "net_price_move",
]


def require(test, message):
    if not test:
        raise ValueError(message)


def transform(frame):
    """Match k4_defi_kan.transform without importing the training stack."""
    x = frame[LOG_COLS + ["has_flash", "profit_usd", "to_created_today"]].astype(float)
    x[LOG_COLS] = np.log1p(x[LOG_COLS].clip(lower=0))
    x["profit_usd"] = np.sign(x.profit_usd) * np.log1p(x.profit_usd.abs())
    values = x.to_numpy(dtype=np.float32)
    require(np.isfinite(values).all(), "Nonfinite K4 features")
    return values


def psi(ref, sample):
    """Use t4_drift_monitor.psi with the same deciles, clipping and smoothing."""
    edges = np.unique(np.quantile(ref, np.linspace(0, 1, 11)))
    if len(edges) < 3:
        return 0.0

    def proportions(v):
        return np.histogram(np.clip(v, edges[0], edges[-1]), edges)[0] / len(v) + 1e-4

    p, q = proportions(ref), proportions(sample)
    return ((q - p) * np.log(q / p)).sum()


def k4_checks(root):
    df = pd.read_parquet(root / K4)
    require(df.y.isin([0, 1]).all() and df.y.sum() == 40, "Unexpected K4 labels")
    require((df.y.eq(1) == df.stratum.eq("attack")).all(), "Inconsistent K4 targets")
    # Keep the five 2024 dates without a target in the calibration inventory.
    audit = (
        df.assign(
            no_flash=df.y.eq(1) & df.has_flash.eq(0),
            no_pool_zero_moves=df.y.eq(1)
            & df.n_pools.eq(0)
            & df.max_price_move.eq(0)
            & df.net_price_move.eq(0),
        )
        .groupby("day")
        .agg(
            sampled_rows=("y", "size"),
            targets=("y", "sum"),
            targets_without_flash_event=("no_flash", "sum"),
            targets_no_pool_and_zero_moves=("no_pool_zero_moves", "sum"),
        )
        .reset_index()
    )
    cal = audit[audit.day.str.startswith("2024")]
    require(len(cal) == 12 and cal.targets.gt(0).sum() == 7, "K4 calibration coverage")
    tv = pd.read_csv(root / TV4)
    require(not tv.duplicated(["split", "day"]).any(), "Repeated TV4 split and day")
    require(set(tv.split) == set(TRAIN_END), "Unexpected TV4 splits")
    require(np.isfinite(tv.psi_median).all(), "Nonfinite TV4 PSI")
    require(tv.attack_rank.dropna().ge(1).all(), "Invalid TV4 ranks")
    require(len(tv) == 58 and tv.quiet.sum() == 28, "TV4 monitor coverage")
    x = transform(df)
    background = df.stratum.eq("background").to_numpy()
    years = df.day.str[:4].astype(int).to_numpy()
    by_day = df.groupby("day").indices
    rows = []
    for split, end in TRAIN_END.items():
        ref = x[(years <= end) & background]
        part = tv[tv.split.eq(split) & ~tv.quiet]
        expected = {d for d in by_day if int(d[:4]) >= end + 2}
        if split == "t2024":
            expected = {d for d in expected if d.startswith("2024")}
        require(set(part.day) == expected, f"Missing K4 dates in {split}")
        for row in part.itertuples():
            idx = by_day[row.day]
            bg = idx[background[idx]]
            targets = int(df.y.iloc[idx].sum())
            require(
                (targets > 0) == pd.notna(row.attack_rank), "Missing or unexpected rank"
            )
            require(
                len(ref) > 0 and len(bg) > 0, "Empty reference or background sample"
            )
            mixed, matched = [
                np.median([psi(a, b) for a, b in zip(ref.T, x[ids].T)])
                for ids in (idx, bg)
            ]
            np.testing.assert_allclose(mixed, row.psi_median, rtol=0, atol=1e-12)
            rows.append(
                (
                    split,
                    row.day,
                    len(ref),
                    len(idx),
                    len(bg),
                    targets,
                    row.attack_rank,
                    mixed,
                    matched,
                )
            )
    daily = pd.DataFrame(
        rows,
        columns=[
            "split",
            "day",
            "train_background_rows",
            "all_rows",
            "background_rows",
            "targets",
            "best_attack_rank",
            "psi_all_strata",
            "psi_background",
        ],
    )
    once = daily[daily.split.ne("t2026") & daily.targets.gt(0)]
    require(
        once.day.nunique() == len(once) == 20 and once.targets.sum() == 22,
        "Expected 22 targets on 20 unrepeated dates",
    )
    summary, groups = [], []
    for scope, data, full in [
        ("t2024_t2025", once, tv[tv.split.ne("t2026")]),
        ("including_t2026", daily[daily.targets.gt(0)], tv),
    ]:
        for column in ("psi_all_strata", "psi_background"):
            rho = spearmanr(data[column], -data.best_attack_rank).statistic
            summary.append(
                (
                    scope,
                    column,
                    len(data),
                    data.day.nunique(),
                    data.targets.sum(),
                    data[column].mean(),
                    rho,
                )
            )
        for quiet, part in full.groupby("quiet"):
            groups.append(
                (
                    scope,
                    "quiet" if quiet else "K4",
                    len(part),
                    part.day.nunique(),
                    part.psi_median.mean(),
                    part.psi_median.median(),
                )
            )
    return {
        "k4_dates": audit,
        "k4_psi_daily": daily,
        "k4_psi_summary": pd.DataFrame(
            summary,
            columns=[
                "scope",
                "comparison",
                "split_days",
                "unique_days",
                "target_observations",
                "mean_daily_median",
                "spearman_vs_negative_best_rank",
            ],
        ),
        "tv4_psi_groups": pd.DataFrame(
            groups,
            columns=[
                "scope",
                "sample",
                "split_days",
                "unique_days",
                "mean_daily_median",
                "median_daily_median",
            ],
        ),
    }


def em_checks(root):
    d = pd.read_csv(root / TV8 / "em_positive_control.csv")
    published = pd.read_csv(root / TV8 / "em_positive_control_summary.csv")
    require(
        d[["target", "em", "abs_err"]].apply(lambda x: x.between(0, 1)).all().all(),
        "Invalid TV8 probabilities or errors",
    )
    # TV8's target is the realised fraction after rounding the class count.
    shares = [0.01, 0.02, 0.05, 0.10, 0.20]
    d["share"] = pd.cut(
        d.target, [0, 0.015, 0.03, 0.07, 0.15, 0.3], labels=shares
    ).astype(float)
    np.testing.assert_allclose(d.share, d.target.round(2), rtol=0, atol=1e-12)
    np.testing.assert_allclose(d.abs_err, (d.em - d.target).abs(), rtol=0, atol=1e-12)
    expected = {
        (c, t, s, r)
        for c in [25, 30]
        for t in range(c + 5, c + 10)
        for s in shares
        for r in range(50)
    }
    keys = ["cutoff", "step", "share"]
    observed = set(d[keys + ["draw"]].itertuples(index=False, name=None))
    require(
        len(d) == len(expected) and observed == expected, "Incomplete TV8 draw grid"
    )
    by_step = d.groupby(keys)
    require(by_step.target.nunique().eq(1).all(), "Realised share varies within a cell")
    cells = by_step.agg(
        realised_share=("target", "first"),
        draws=("draw", "size"),
        median_abs_err=("abs_err", "median"),
    ).reset_index()
    cells["limit"] = cells.share / 4
    cells["above_limit"] = cells.median_abs_err > cells.limit
    cells["above_realised_limit"] = cells.median_abs_err > cells.realised_share / 4
    pooled = d.groupby("share").agg(
        draws=("draw", "size"),
        median_abs_err=("abs_err", "median"),
        median_em=("em", "median"),
    )
    pooled["limit"] = pooled.index / 4
    pooled["works"] = pooled.median_abs_err <= pooled.limit
    pooled["steps_above_limit"] = cells.groupby("share").above_limit.sum()
    pooled["steps_above_realised_limit"] = cells.groupby(
        "share"
    ).above_realised_limit.sum()
    pooled = pooled.reset_index()
    pd.testing.assert_frame_equal(
        pooled[published.columns], published, check_exact=False, rtol=0, atol=1e-12
    )
    return {"em_by_step": cells, "em_by_share": pooled}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, default=Path.cwd())
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    outputs = {**k4_checks(args.root), **em_checks(args.root)}
    args.output.mkdir(parents=True, exist_ok=True)
    for name, table in outputs.items():
        table.to_csv(
            args.output / f"{name}.csv",
            index=False,
            float_format="%.12g",
            lineterminator="\n",
        )
    print(outputs["k4_psi_summary"].to_string(index=False))
    print(outputs["em_by_share"].to_string(index=False))


if __name__ == "__main__":
    main()
