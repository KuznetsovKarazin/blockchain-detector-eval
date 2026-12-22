# TV19 monitor checks

These descriptive checks were added after the original results were known.
Run from the repository root with the packages in `requirements-tv.txt`.

```bash
python scripts/tv19_monitor_checks.py --output /tmp/tv19-monitors
diff -r results/tv19_20261222/monitors /tmp/tv19-monitors
```

The script uses archived features, ranks and resampling draws. It trains no models
and needs no network access. The six CSV files use LF line endings and 12 significant
digits for floating-point values. The checks against earlier tables run before
output rounding, with absolute tolerance 1e-12.

## Ethereum K4

Inputs are `results/kan/k4_20261024_204829/features.parquet` and
`results/kan/tv4_20261031_005129/monitors_by_day.csv`.

- `k4_dates.csv` counts sampled rows and targets on all 49 K4 dates. Of the 12
  dates used to calibrate threshold I in 2024, seven have at least one target.
  The extractor records zero for the flash indicator on four of 40 targets
  (2022-11-08, 2023-06-06, 2024-10-13 and 2025-07-24). Three test targets
  (2026-03-15, 2026-04-20 and 2026-07-01) have no detected pool and zero
  maximum and net price changes. These are feature checks only.
- `k4_psi_daily.csv` reconstructs the TV4 median population stability index
  (PSI) across 14 transformed features for all 30 K4 split-day rows. Each
  split uses training background through 2022, 2023 or 2024 respectively.
  The first comparison uses all sampled rows on the evaluation day without
  weighting. The second keeps only background rows on that day. Both use
  training deciles, clipping and the smoothing rule in `t4_drift_monitor.py`.
- `k4_psi_summary.csv` uses only dates with a ranked target. The t2024 and
  t2025 splits cover 22 targets on 20 distinct dates. TV4 reports the best
  rank of the day for LightGBM, seed 0, with all earlier training years.
  Each date contributes once, including 2024-11-14 with its three targets.
  Comparing background with background changes the mean daily median from
  0.361678 to 0.037902. Spearman correlation with the negative best rank
  changes from -0.210494 to +0.032266. Rows including t2026 reuse five
  dates under a later training cut-off.
- `tv4_psi_groups.csv` reports both means and medians of the archived daily
  PSI by quiet/K4 group. It includes K4 days without targets. Including t2026
  gives 28 quiet and 30 K4 split-day rows, with means 0.319006 and 0.385159.
  Quiet-day values come directly from TV4.

## Elliptic EM positive control

Inputs are `em_positive_control.csv` and `em_positive_control_summary.csv`
in `results/transactions/tv8_20261103_222347/`. The script checks all 2,500
draw identifiers and recomputes the absolute errors against their realised
shares. TV8 rounds the number of illicit transactions to an integer, so these
shares differ slightly from the five nominal fractions.

- `em_by_share.csv` pools 500 draws at each nominal share. All five median
  absolute errors meet the TV8 limit of one quarter of the nominal share.
- `em_by_step.csv` checks the same limit for each cell of 50 draws. Of the
  ten steps per share, 5, 5, 3, 1 and 1 exceed the limit at 1%, 2%, 5%, 10%
  and 20% respectively. The same 15 of 50 cells exceed a quarter of the
  realised share. Resampling within a step leaves open whether its conditional
  score distributions agree with calibration.
