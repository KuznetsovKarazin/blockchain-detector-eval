# TV19 · K4 workload checks

From the repository root, using Python 3.10+ and the standard library, run

```sh
python scripts/tv19_workload_checks.py --output /tmp/tv19-workload
for csv in results/tv19_20261222/workload/*.csv; do
    cmp "$csv" "/tmp/tv19-workload/$(basename "$csv")" || exit 1
done
```

The six CSVs use LF line endings and nine decimal places for floating-point outputs.
The script checks the five input and four output checksums in the TV18 manifest
(after normalizing CRLF to LF), verifies all 840 overlapping daily counts against
TV12 and TV15, and reconstructs the 72 TV18 summary rows from 5,040 daily counts.
It operates on archived tables. No retraining, raw transaction extraction or
reordering of individual alert scores is needed for this check.

## Joint sensitivity, post hoc

For each model and week, compute the mean absolute deviation of daily alert
counts from ten. Compare nine fixed calibrations F (all eight reference days
and eight leave-one-day-out choices) with three sequential histories S
(3,600, 7,200 or 10,800 blocks using budgets of 5, 10 or 15 per history).
The minimum gap across the 27 pairs is the smallest fixed MAE minus the
largest sequential MAE. Comparisons use unrounded seven-day sums. A positive
gap requires a strict improvement for every pair. Some calibrations produce
identical thresholds. Comparisons share data and are dependent.

- `weekly_robustness.csv` reports the 12 MAEs, the gap and the numbers of
  improved and tied pairs for each of the 60 model–week combinations.
- `robustness_summary.csv` counts weeks with a positive gap. The primary
  comparison uses F with all eight days and S with 7,200 blocks. The stricter
  joint criterion holds for 18 of 18 later combinations (X11) and 26 of
  42 screened combinations (X8b). The smallest X11 gap is 8/7 alerts per
  day for RF in the week starting 12 October 2026. These calendars evaluate
  workload. They cannot establish detection rates on future incidents.
- `sensitivity.csv` gives TV18 metrics plus percentage changes in mean alerts
  relative to F and the minimum daily review capacity. The queue starts
  empty each week. Daily service follows arrivals. To clear a week, every
  suffix of days must have average arrivals at most the capacity. The code
  checks the smallest integer capacity by replay and takes the thirteenth
  smallest value for at least 13 of the 14 screened weeks. For F and S with
  7,200 blocks the capacities are 90 and 25 (LightGBM), 79 and 46
  (logistic regression), 25 and 26 (RF). Overload frequency need not
  track MAE. On X8b, logistic regression exceeds ten on 66 days under F
  and on 73, 59 and 60 days under the three increasing S histories.

## Other checks

- `attack_exclusions.csv` compares F and S with 7,200 blocks at budget ten
  using TV12 attack detections and other alarms. A blank date includes all
  13 targets. Omitting 2025-07-24 gives the EmptySetReserve sensitivity
  analysis (Table S1). Other rows remove each remaining date in turn.
  Changes are S minus F, relative to F for percentages. Other alarms have
  no adjudicated false-positive label.
- `priority_balance.csv` sums 13 separate attack-day queues. Each includes
  prior-day carry-in plus new alerts minus up to ten reviews. The script
  checks all 78 TV18 rows against TV12, verifies rank and review consistency,
  and lists dates of flagged targets outside the same-day quota. Later
  resolution is unobserved.
- `sampling_check.csv` joins the 12 shared cells of the TV13 resampling
  summary (X9b, 1,000 draws) and the TV14 exact sampling summary (X10d,
  background sample size 3,000). Both report the mean probability that
  an overloaded day appears within budget, averaged over overloaded days.
  This check compares archived estimates and exact results.
