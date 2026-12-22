# TV — Temporal validity of learned detectors (protocol, fixed before the runs)

Written 2026-10-30, before any TV script was run. Changes after the first run
are listed at the end of this file with their date and reason.

The study asks which part of a detector survives the move to a later period:
the **ranking** (AP, within-day rank), the **threshold** chosen for an alarm
budget, or the **label-free monitor** that should notice a failure. It reuses
the T (Elliptic, Elliptic++) and K4 (Ethereum DeFi) data and adds the
experiments below. Runs T1–T5 and `k4_20261024_204829` are the baselines.

## Hypotheses and decision rules

| ID | Hypothesis | Decision rule |
|---|---|---|
| HV1 | Causal wallet features (computed only from transactions up to the row's step) do at least as well as the 55 Elliptic++ lifetime features under the temporal address-disjoint protocol, and the random-split score drops when only causal features are used. | Supported if, under P3, mean LightGBM AP(causal) ≥ AP(lifetime) − 0.02 AND under P1 AP(causal) < AP(lifetime) − 0.02. Reported for RF as well. |
| HV2 | The order of model families is stable over training cut-offs, while absolute AP varies strongly. | Supported if the tree ensembles rank first at every cut-off with a non-degenerate test set (Kendall τ between cut-off rankings ≥ 0.6) and the AP of the best model varies by more than a factor 1.5 across cut-offs. |
| HV3 | A threshold fixed on the previous period exceeds its alarm budget; a per-day top-k rule keeps the budget by construction and keeps at least half of the fixed threshold's recall. | First part: achieved/planned alarms > 2 at both budgets for at least half of the models. Second part: recall(top-k) ≥ 0.5 × recall(fixed). |
| HV4 | Input-drift monitors fire on every period or on none; an output monitor (estimated positive share) misreads a detector failure as "fewer attacks". | Input monitor uninformative if Spearman ρ(monitor, AP) is below 0.3 in absolute value. Output-monitor misreading: at least one period where AP falls by half or more while the estimated share falls too. |
| HV5 | On K4, models rely more on attacker set-up features than on manipulation features. | Supported if removing set-up features (nonce, gas_used, to_created_today, n_contracts) lowers LightGBM test AP more than removing mechanism features (has_flash, n_flash, flash_to_pool, max_price_move, net_price_move, n_pools). |

## Experiments

* **X1 (tv1_wallet_causal.py).** For every address and step, causal features
  from the transactions of that address up to and including the step:
  counts sent / received (cumulative and at the step), number of active steps,
  steps since first appearance, and min / mean / max over its past sent and
  received transactions of the Elliptic++ transaction columns `total_BTC`,
  `fees`, `size`, `num_input_addresses`, `num_output_addresses`,
  `in_BTC_total`, `out_BTC_total`, `in_txs_degree`, `out_txs_degree`.
  Protocols P1, P1b, P2, P3 as in T5 (same row sets, same seeds, RF and
  LightGBM, 3 seeds), plus P5: temporal rows whose test part is the rows at
  steps >= 35 of addresses with no row at steps <= 34 (added before the first
  run, 2026-10-30). Feature sets: lifetime (55), lifetime without time
  features (P4 set), causal, causal + lifetime. **A1** is this feature-set
  grid. Labels: the Elliptic++ wallet class (lifetime). A causal label
  (illicit if any transaction of the address up to the step is labelled
  illicit) is computed and its agreement with the wallet class is reported;
  it is used as a sensitivity row, not the headline.
* **X2 (tv2_rolling.py).** Rolling origin. Elliptic: train on steps ≤ c,
  validate on c+1..c+4, test on c+5..c+9, for c ∈ {20, 25, 30, 35, 40}
  (c = 40 has test 45–49). K4: train ≤ year Y−1 end, validate on year Y,
  test on year Y+1, for Y ∈ {2023, 2024} (test 2024, 2025–2026), plus the
  original split. Models as in T1 / K4 (LightGBM, RF, logistic regression,
  MLP; KAN in the K4 rows only as in K4). **A2**: training window = all past
  vs the last 10 steps (Elliptic) / last 2 years (K4).
* **X3 (tv3_quiet_days.py).** Ethereum days without a DeFiHackLabs mainnet
  incident within ±3 days: 8 in 2024, 8 in 2025 and 6 in 2026 (up to the
  last complete month), drawn uniformly with seed 20261030. Same extraction
  as K4 (flash stratum complete, background sample of 3,000 with weights; no
  attack or protocol stratum). Thresholds from the K4 validation year are
  applied to these days; the achieved alarms per day are the deployment-like
  false-alarm estimate.
* **X4.** Threshold strategies on the X2 / X3 scores: fixed (validation),
  rolling quantile over the previous 7 days / 3 steps, top-k per day / step.
  Budgets 1 and 10 per day (K4); 1 % and 5 % of the step's transactions
  (Elliptic).
* **X5 (t3 extension).** Optuna, 40 TPE trials each for GraphSAGE and GAT,
  objective validation AP, as in T3.
* **X6.** Monitors per test step / day: PSI median over features, domain
  classifier AUC (train vs period), EM-estimated positive share, mean score.
  Correlated with the true AP per period.
* **A3.** K4 feature-group ablation for HV5, temporal split, 5 seeds.

## Reporting

AP (sklearn, non-interpolated) next to the base rate; 5 seeds for learned
models (3 for X1 as in T5); 90 % bootstrap intervals over days / steps with
the seed mean recomputed in each resample; achieved alarms per day next to
every budget; no hypothesis tests on the 13 K4 test attacks. Every run writes
a manifest. Elliptic labels are not committed.

## Changes after the first run

* 2026-10-30, X1: post-hoc feature set `causal_no_degree` (the causal set
  without `in_txs_degree` / `out_txs_degree`) on P2, P3 and P5. Reason: a
  transaction's out-degree is known only once its outputs are spent, so the
  causal set could carry information from the end of the step. Reported as a
  sensitivity row, not a hypothesis test.
* 2026-10-31, X4 on K4: the per-day top-k rule counted a background row of
  weight w as w alarms as soon as its rank fell inside k, so top-k overshot
  its own budget (up to 15 alarms/day at k = 1). The row that crosses the
  budget is now counted in part (`topk_alarms` returns the share of the row's
  weight inside k; attacks have weight 1). The K4 runs were repeated
  (`tv4_20261031_005129`, `tv4_20261031_014421`); ranking, fixed thresholds,
  monitors and A3 are unchanged, and the first runs were removed.
* 2026-10-31, X4 on K4: the rolling-quantile rule over the previous 7 days
  was not run. K4 test days are incident days spread over the year plus 22
  quiet days, so there are no 7 consecutive previous days to take a quantile
  from. The threshold fixed on the quiet validation days (`fixed_quiet`)
  is reported as a second fixed rule instead.
* 2026-10-31, HV4: "the estimated share falls too" is read as: the EM
  estimate at the step is lower than at the previous test step (test steps
  of different cut-offs do not overlap). The steps where the estimate is
  below half the true share are listed as well.
* 2026-10-31, X5: one Optuna study runs longer than the 2-hour job limit;
  the study is stored in sqlite and continued with `--run`. The TPE sampler
  is re-seeded on each continuation.

## Round 2 (fixed 2026-11-03, before any of its runs)

Added after an external review of the first draft. Each item names what it
lets the paper claim; numbers of round 1 are not changed by it.

* **X1c — lifetime vs prefix of the same aggregates (HV6).** The 60 causal
  aggregates are recomputed over the whole history of the address
  (`causal_full`: every cumulative column takes the value of the address's
  last step, `steps_since_first` becomes the address's span, the per-step
  counts `n_*_t` stay as they are). Point of evaluation of `causal`: the end
  of step t, all transactions of steps <= t. Same protocols, models and seeds
  as X1. Decomposition under P2, P3, P5 (LightGBM, wallet label):
  future effect = AP(causal) - AP(causal_full); representation effect =
  AP(causal_full) - AP(lifetime). **HV6:** under P3 the future effect is
  >= 0.05 AP and under P1 AP(causal_full) >= AP(causal) - 0.01 (the future
  helps on a random split and hurts on a temporal one). Reported whether it
  holds or not.
* **X6b — label-shift estimate, population and assumption.** (a) The EM
  estimate is computed on all transactions of the step as well as on the
  labelled ones; the labelled-only value is the one comparable to the true
  share. (b) Positive control: for cut-offs 25 and 30 (no regime change in
  the test steps), the labelled test transactions of each step are
  resampled to an illicit share of 1, 2, 5, 10 and 20 % (p(x|y) unchanged);
  EM "works" if its median absolute error is <= 0.25 times the target share.
  (c) Assumption check: a classifier (LightGBM, 5-fold, features only)
  separates illicit transactions of steps 35-42 from those of steps 43-49;
  controls: licit 35-42 vs 43-49, and illicit 35-38 vs 39-42. p(x|y) is
  called shifted if the illicit AUC is >= 0.15 above the illicit control.
  The PSI result is narrowed to: PSI detects the change of inputs but does
  not order the steps by AP.
* **A3b — preparation vs execution, and a frozen detector.** K4 t2025,
  LightGBM and RF, 5 seeds. Groups: preparation = nonce, to_created_today;
  execution = gas_used, n_contracts; mechanism unchanged. Retrained without
  each group (as A3). Frozen-model check: the full model of each seed scores
  the test attacks with nonce and to_created_today replaced by the values of
  a random background row of the same day (20 draws); reported as the median
  within-day rank of the attacks and top-k recall at 1 and 10 per day.
  Descriptive; it changes a feature vector, not an attack, and is reported as
  such ("evasion" stays a hypothesis).
* **X4b — sampling uncertainty of alarm counts.** K4 alarms per day are split
  by stratum (flash, protocol, background; flash and protocol are complete,
  background is a uniform sample of 3,000 per day with weight = day count /
  3,000). 90 % intervals: 2,000 bootstrap resamples of the background rows
  within each day, in the validation year (threshold re-fitted) and in the
  test year together; the seed is fixed. The paper reports alarms per day
  with these intervals and says "alarms on days without a known incident"
  instead of false alarms.
* **X7 — fully processed days (pilot).** One quiet 2025 day is processed in
  full (all transactions with receipts and logs) and the alarm count of the
  fixed thresholds is compared with the sample estimate and its X4b
  interval. Only if the pilot fits the machine (15 GB, 2-hour jobs): 2-3
  windows of 7 consecutive days, on which a sequential budget rule (threshold
  from the previous days' scores only, updated each hour) is compared with
  per-day top-k. Both are detection after execution, not prevention.

### Changes in round 2

* 2026-11-03, X4b: a pilot run showed that at 1 alarm/day no sampled
  background row of 2025-26 lies above the fixed thresholds; all alarms come
  from the complete flash stratum. A bootstrap over the sampled rows cannot
  bound background transactions the sample never drew, so a Clopper-Pearson
  90 % interval of the share of background transactions above the threshold
  (times the background transactions per day) is reported next to it.
* 2026-11-04, X7: the pilot (2025-02-01, run `results/kan/tv10_20261104_031501`)
  extracted and scored all 1.11 M successful transactions in about 4 minutes
  on the job machine. Its flash-stratum alarms equal the sample's exactly;
  1-46 further alarms per threshold come from background transactions that
  the 3,000-row sample did not contain (sample estimate 0 in every cell,
  within the Clopper-Pearson bound). Because full days are cheap, X7 is
  extended before any further run: (i) all 22 quiet days are processed in
  full, and the quiet-day alarms per day of the fixed thresholds (seed 0,
  logistic regression, RF, LightGBM; budgets 1 and 10; thresholds fitted as
  in tv4 on the sampled validation year) are counted exactly on the 14 test
  days of t2025; as a sensitivity, the fixed_quiet threshold is also refitted
  on the 8 fully processed quiet days of 2024. (ii) Two windows of 7
  consecutive days without a DeFiHackLabs mainnet incident within +-3 days,
  one in 2025 and one in 2026 (first such window after a seeded uniform
  start date, seed 20261104), are processed in full; on them a sequential
  rule (threshold = score quantile that would have given b alarms per day
  over the previous 24 hours of scored transactions, updated every 300
  blocks, about one hour) is compared with the fixed thresholds and the
  retrospective per-day top-k. Reported: alarms per day and their spread
  over days. All of this is detection after execution.

## Round 3 (fixed 2026-12-20, before any count of its runs)

Context: a journal decision asked for a stronger contribution. Round 3 adds two
analyses with the frozen seed-0 models of t2025 and the thresholds of X7
(script `scripts/tv12_attack_days.py`, run `results/kan/tv12_20261220`). No
model, feature, threshold rule or setting is changed.

* **X8a, paired detection on attack days.** Each of the 13 test attacks of
  t2025 (2025-26) is placed in its fully processed day (all successful
  transactions; the labelled attack transaction is kept, every other listed
  incident transaction is excluded as in K4); the two previous days are
  processed in full as history. For logistic regression, RF and LightGBM at
  budgets 1 and 10, an attack is detected by a rule if its score reaches the
  rule's threshold at its block: fixed_incident (sampled 2024 incident days),
  fixed_quiet_full (8 fully processed 2024 quiet days) and sequential_24h
  (b-th highest score over the previous 7,200 blocks, updated every 300
  blocks from the first block of the attack day). Reported per model and
  budget: attacks detected by both rules, only the fixed, only the
  sequential, neither; whether the history window of the attack's chunk lies
  inside the processed blocks; and the other alarms of each rule on the
  attack day. Check: the attack score of the full day must equal the score of
  the same transaction in the K4 run. 13 attacks: descriptive, no tests.
* **X8b, frozen workload on new windows.** Calendar grid of 7-day UTC windows
  starting 2025-01-06 every 14 days up to 2026-09-30 (39 candidates), each with
  two preceding history days. A candidate is excluded if any of its nine days
  is a day of the original X7 tables, or if a DeFiHackLabs mainnet incident is
  listed within +-3 days of an evaluation day, or if any of the nine days is
  missing from the AWS listing (3 tables). This gives 14 windows
  (`window_inventory.csv`, filled before any count); all are used, without
  replacement or early stopping. Compared on the same fully processed days:
  fixed_quiet_full and sequential_24h, budget 10 primary and 1 secondary.
  Reported per model and window: days above b and above 2b, the paired
  transitions (both / fixed only / sequential only / neither above b), mean
  absolute deviation from b, total excess and shortfall, with the spread over
  windows. Models are not pooled as independent observations. These days have
  no known incident; the comparison says nothing about recall or false-positive
  rate.
* Check before both: one quiet test day of X7 (2025-02-01) must reproduce its
  X7 alarm counts exactly for fixed_incident and fixed_quiet_full.
* Wording: protocol file entries are dated; the paper describes the actual
  order (round 1 before its runs, round 2 after the first review, round 3
  after a journal decision) and does not call the whole study pre-registered.

## Round 4 (fixed 2026-12-21, before any of its runs)

Context: an external pre-submission review of the round-3 manuscript (2026-12-21)
recomputed the published tables and asked for comparisons at matched load, a
check of the sample estimator, a completeness ledger, a broader incident list and
a leakage control on Elliptic. Round 4 uses the frozen seed-0 models and score
caches of rounds 2-3 (script `scripts/tv13_round4.py`, run
`results/kan/tv13_20261221`) and, for Elliptic, the existing rolling-origin script
with a feature option. Nothing of rounds 1-3 is changed or re-selected.

* **X9a, matched-load curves (K4).** Budgets b in {1, 2, 3, 5, 7, 10, 15, 20, 30,
  50} per day. fixed_quiet_full: threshold from the 8 fully processed 2024 quiet
  days (as in X7); sequential_24h: as in X8. For every b and rule: attacks
  detected among the 13 X8a attacks and other alarms on their days, and mean
  alarms per day on the 98 X8b days. Matched load is defined on the X8b days only
  (no attack is used to choose it): for each fixed b, the sequential budget whose
  mean X8b load is closest to the fixed rule's mean X8b load. Reported: paired
  detections (both / fixed only / sequential only) and other alarms at those
  pairs, and the full curves. Descriptive, 13 attacks.
* **X9b, resampling the sample design (K4).** On the 14 X7 quiet test days with
  full scores: 1,000 draws per day of a two-stratum design (flash-loan stratum
  complete; 3,000 transactions drawn uniformly without replacement from all other
  transactions, weight = count / 3,000). This simplifies the K4 design (the
  attacked-contract stratum is folded into the background). Thresholds
  fixed_incident and fixed_quiet_full (sampled 2024) at b = 1, 10. Reported per
  model and budget: relative bias of the mean estimate, share of draws with
  estimate <= b when the exact count is > b (wrong pass), share of draws above the
  exact count, 5-95 % range of the 14-day total.
* **X9c, completeness ledger (K4).** For each fully processed day of X8a and X8b
  (with history days): scored transactions, first and last block, distinct blocks,
  block numbers missing inside the range and continuity with the next day. Missing
  block numbers are checked against the AWS `blocks` table (transaction_count);
  a day is complete if every missing block has no transaction.
* **X9d, broader incident list (K4).** All DeFiHackLabs mainnet PoCs with a dated
  heading (no flash-loan or transaction-link filter). The 14 X8b windows are
  re-checked against +-3 days; the X8b summary is repeated on the windows that
  remain. The original list (mainnet, flash loan in the PoC, transaction link)
  stays the primary definition; the paper names it explicitly.
* **X9e, Elliptic leakage control.** Rolling origin (X2 cut-offs, all-past
  window) for LightGBM (5 seeds) and logistic regression with the 93 local
  features only (no Elliptic aggregates, no computed neighbour features).
  Reported: period AP per cut-off against the AF+NB run, fixed/rolling/top-k
  alarm shares, and the seed-0 monitors (PSI on local features, mean score,
  EM) with their Spearman correlation with step AP.
* **X9f, data audits.** (i) Mapping of the 40 K4 incident records to their
  linked and found transactions (records without a found transaction, records
  with several). (ii) Elliptic++ wallet protocols: unique addresses and repeated
  (address, step) pairs per test set, and the share of positive test addresses
  that already have a labelled illicit transaction at their first scored step.
* **Post hoc (labelled as such in the paper).** A reviewer's queue scenario on
  the 14 X8b windows (empty queue at the start of each window, capacity b
  per day, one task per alarm) and the X8b summary without the two windows with
  the largest fixed-rule excess for LightGBM. Both were chosen after the results
  were seen and are reported as sensitivity only.

### Change in round 4 (2026-12-21, before the X9e run of this variant)

* X9e: Šafář et al. (2026, Forensic Sci. Int.: Digital Investigation 57, 302124)
  report that only the first 21 of the 94 local Elliptic features (time step
  included) describe the transaction itself; the others are address aggregates
  taken at block 575,059, after the test period. A second variant `tx` (the 20
  transaction-scoped features after the time step) is added to the `local`
  variant; both are reported. The `local` run had started before this change.

### Correction note on X9b (2026-12-21, after round 4)

The X9b bullet above names the second threshold "fixed_quiet_full (sampled
2024)". The script used `fixed_quiet`, the threshold fitted on the *sampled*
2024 quiet days, which is what "sampled 2024" describes; `fixed_quiet_full` is
the threshold fitted on the fully processed days. The round-4 text is left as
written. Round 5 adds the fully processed threshold (X10d).

## Round 5 (written 2026-12-21; exploratory, all data already seen)

Context: a second external review of the round-4 manuscript, with its own
recomputation from the released aggregates, showed that the X9a pairing depends on
the calendar used to form it. Every analysis in this round is defined after the
results of rounds 1-4 were seen. It is reported as exploratory, with no hypothesis
attached, and 2026 is not treated as an independent hold-out. Frozen seed-0
models, existing score caches; script `scripts/tv14_round5.py`, run
`results/kan/tv14_20261221`. Nothing of rounds 1-4 is changed.

* **X10a, transfer of matched pairs (K4).** X9a curves split by calendar year
  of the X8b windows (2025: 8 windows / 56 days; 2026: 6 / 42). Gap
  g = |A_S - A_F| / A_F on summed alarms. (i) pairs formed on 2025 (rule of X9a,
  ties to the smaller b) and evaluated on 2026; (ii) pairs re-formed before each
  2026 window from all windows that end at least 3 days before it (expanding
  history); (iii) all 10 x 10 budget pairs per model: count meeting tolerance
  5 / 10 / 20 % in 2025, in 2026 and in both; min over pairs of max(g2025, g2026);
  the same with one window left out at a time. Attack outcomes for (i) and (ii)
  on the 5 attack days of 2026 (only their own history).
* **X10b, budget chosen for a capacity of ten (K4).** For each model and rule,
  the largest b on the grid whose mean load is <= 10 per day (a) on the 2025
  windows, (b) on the windows completed before each 2026 decision; b = 1 with a
  flag if none qualifies. Reported on the 2026 windows: mean load, days > 10, alarms
  above 10, largest day, and on the 5 attack days of 2026: detected attacks and other
  alarms.
* **X10c, review capacity (K4, b = 10).** Per window, daily capacity c, queue
  Q_t = max(0, Q_{t-1} + A_t - c) from an empty queue. Least constant integer
  capacity clearing the window c* = max_s ceil(sum_{t>=s} A_t / (T - s + 1));
  capacity clearing 13 and 14 of 14 windows; weeks with a backlog, end-of-window
  and largest daily backlog, task-days at c = 10; the 2025 c* reused in 2026.
  Leave-one-window-out ranges of the X8b direction (MAE, total alarms, days > b).
* **X10d, analytic sampling risk (K4, X7 test days).** For each day, model,
  b in {1, 10} and threshold I (fixed_incident), Q (fixed_quiet, sampled 2024)
  and F (fixed_quiet_full): L = alarms in the complete flash-loan stratum,
  N = other transactions, K = their alarms. For a simple random sample of n
  from N, P(wrong pass) = P(X <= floor((b - L) n / N)), X ~ Hypergeom(N, K, n),
  for days with L + K > b (0 if L > b). n in {3,000; 30,000; 100,000}. The
  share of the background that a one-look test needs to certify a day within
  budget at alpha = 0.05 with zero hits, and the expected share of rows scored
  by a stop-at-(b+1)-th-alarm audit in random order. Check against X9b (n = 3,000).
* **X10e, attack-day sensitivity (K4, b = 10).** X8a other alarms with one attack
  day left out at a time, by year, and dates of targets missed by all rules on
  the X9a grid.

## Round 6 (written 2026-12-21, before any score of its days was computed in this repository)

Context: the review of the round-5 manuscript proposed a check of the transfer result on
weeks that no earlier round used, and fixed a calendar and an analysis plan before its own
scoring. Its author then scored the first evaluation day (2026-09-28) with refitted models
and reported fixed-threshold counts for that day; we have read those counts. Nothing else of
the new weeks is known to us. This round adopts that calendar and plan unchanged. Script
`scripts/tv15_new_windows.py`, run `results/kan/tv15_20261221`. Frozen seed-0 models and
thresholds of rounds 3-5; nothing is refitted or re-selected.

* **Calendar.** The X8b grid continued every 14 days after its last listed window: all six
  windows that ended by 2026-12-21, evaluation weeks starting 2026-09-28, 10-12, 10-26,
  11-09, 11-23 and 12-07 (UTC), each with two preceding history days; 42 evaluation and 12
  history days. No window is removed for incidents. The stream is every successful
  transaction after removal of the incident transactions of the repository's existing
  incident list, as in X8. Missing days are reported, never replaced or set to zero.
* **X11a, primary.** Fixed threshold F (eight fully processed 2024 quiet days) versus the
  sequential rule S at b = 10 (and b = 1): per model and window, MAE from b, days > b and
  > 2b, excess, shortfall, largest day, total alarms; paired window differences S - F of the
  MAE, their mean and the number of windows in which S is lower. Queue at c = b from an
  empty queue per window: end-of-window and largest backlog, weeks with backlog, and the
  capacity c* that clears each window.
* **X11b, transfer.** The 30 X10a pairs formed on 2025 (unchanged) and the three
  X10b capacity choices of 2025 (LightGBM 10 / 7, RF 20 / 7, logreg 1 / 3): load gap
  g = |A_S - A_F| / A_F on the new weeks (undefined if A_F = 0, counted), median, pairs within
  5 / 10 / 20 %, and for the capacity choices the mean load, days > 10 and excess. No new
  selection is made on the new weeks.
* **X11c, traffic.** Successful transactions per day and alarms per million transactions on
  the new weeks against the 2025 and 2026 X8b windows (description of the stream only).
* **Sensitivity (reported separately).** The windows that pass the X8b incident filter
  (+-3 days) with an incident list updated to 2026-12-21.
Detection and false-positive rates are not estimated: there are no labelled attacks in this
round.

### Note on round 6 (written 2026-12-21, after round 6 was run)

Chronology, stated separately: the calendar of round 6 (continuation of the X8b grid) was
chosen before a pilot scoring of 2026-09-28 made outside this repository; the fixed-threshold
counts of that day were known when the round-6 protocol above was recorded; the protocol was
committed (2c42a8c) before any day of round 6 was scored in this repository; the analysis
then ran as written (b1b9822). All six weeks had ended before the protocol was recorded, and
the daily transaction volumes and the incident calendar were public by then. "Frozen models"
in round 6 means the same specification, not stored model objects: as in rounds 3-5,
`tv12_attack_days.Setup` refits the seed-0 models deterministically on the historical K4
training years and recomputes the fixed thresholds from the eight 2024 reference days; no
observation of the later windows is used to fit a model, choose a budget or calibrate F.
S uses the previous 7,200 blocks, including the observed prefix of each evaluation
window. This clarification was added on 2026-12-22.
The protocol text above is left unchanged.

Post hoc analyses (not in the round-6 plan; `scripts/tv16_round6_posthoc.py`, run
`results/kan/tv16_20261221`): the later windows without the pilot week; the pilot week
without the pilot day; overloaded days on the X8b and later calendars and their sum; per-window
extremes of the fixed threshold on all 20 windows; the capacity that cleared the 2025 windows
for the X10b choices, carried over to the later weeks; sequential alarms that lie exactly at
their threshold and the overloaded days under a strict comparison.

### Release clarification and additional checks (2026-12-22)

This dated note leaves the original decision rules in place. The six evaluation
weeks were historical when X11 was recorded. X11a already included the queue at
c = b, the number of weeks with open work and the clearing capacity. X11b included
the 30 previously chosen pairs and three 2025 choices. The incident sensitivity
was planned. Its updated source snapshot is the 18 December commit listed in
`incident_lists.csv`. TV16 additionally transfers each policy's 2025 clearing
capacity and compares the rules with and without equality at the cutoff.

The following analyses were added after seeing results and are descriptive:

* TV16 holds all cutoffs fixed and compares score >= cutoff with score > cutoff
  for both policies on all 42 days, three models and ten budgets. Weekly queues
  start empty. A capacity of ten per day is distinguished from the target b.
* TV17 repeats the original seed-0 K4 logistic fit. It compares stable top-k on
  probabilities with ranking on linear predictors, bounds attainable under ties
  and independent uniform ordering within each tied group. It separately checks
  the identities of the attacks flagged at b = 10 on fully processed days.
* TV17 compares a ratio of mean recalls, a mean over defined step ratios and a
  ratio of pooled detections on Elliptic. The original HV3(b) rule did not
  specify a unique aggregation across steps. This check introduces no new
  decision rule.

### TV18 (2026-12-22, post hoc)

Added after all results were known, descriptive, no decision rule: F recalibrated on seven of the
eight 2024 reference days; S with 3,600 and 10,800 history blocks (budget 5 and 15); peak and final
weekly backlog at c = 10; priority review of at most ten alerts per day on the 13 attack days.
`scripts/tv18_review_sensitivity.py`, run `results/kan/tv18_20261222`.

### TV19 (2026-12-22, post hoc)

The original daily counts and the TV18 variants were visible when these
comparisons were chosen. No protocol decision, model or alert threshold
was changed. For each calendar, week and model, compute the mean absolute
distance from ten alerts over seven days. The joint sensitivity statistic
is the minimum MAE across nine F fits minus the maximum MAE across three
S histories. Compute the sign from integer seven-day error sums. Strict
positivity requires all 27 comparisons to favour S. The comparisons are
dependent. Counts and gaps are descriptive.

Additional checks cover daily overload and service capacity, individual
attack exclusions, priority-queue balances, X9b vs X10d, K4 sample composition
and background-only PSI, and the TV8 EM control by step and share. An
independent implementation replays the X11 portion of TV18 from score tails.
See [reproduction instructions](TV_RELEASE_0.9.1.md).
