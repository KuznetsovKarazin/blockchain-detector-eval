# TV — What survives the next period: ranking, threshold, monitor

Protocol: `docs/PROTOCOLS_TV.md` (hypotheses HV1–HV5 and decision rules,
committed in f862189 before the first run; the changes made after it are
listed at its end). Decision rules are evaluated by
`scripts/tv6_analysis.py`, output `results/tv_analysis_20261031/`.

| Experiment | Run |
|---|---|
| X1 / A1 causal wallet features (Elliptic++) | `results/transactions/tv1_20261030_x1` |
| X2 / X4 / X6 / A2 rolling origin (Elliptic) | `results/transactions/tv2_20261030_x2` |
| X2 / X3 / X4 / X6 / A3 K4 temporal splits, quiet days (rule, logreg, RF, LightGBM) | `results/kan/tv4_20261031_005129` |
| same, MLP and KAN | `results/kan/tv4_20261031_014421` |
| X5 Optuna GraphSAGE / GAT | `results/transactions/tv5_sage_20261030`, `tv5_gat_20261031` |

## Verdicts

| ID | Verdict by the pre-registered rule | In one line |
|---|---|---|
| HV1 | **Not supported** (part 1 holds by a wide margin, part 2 fails) | Causal features beat lifetime features under the temporal split by 0.28–0.31 AP and do *not* lose anything under the random split. |
| HV2 | Elliptic **not supported** (τ = 0.47); K4 **supported** (τ = 0.82, best AP varies 2.0×) | Trees rank first at every cut-off on both data sets, but on Elliptic the order below them moves and collapses at c = 40. |
| HV3 | Elliptic part 1 **not supported**, part 2 supported for mean step recalls only; K4 part 1 **supported**, part 2 **not supported** (logistic regression) | On Elliptic the fixed threshold mostly *under*-alarms; on K4 it over-alarms 5–8× on quiet days. Top-k keeps the budget by construction. |
| HV4 | Elliptic meets the stated criteria. K4 uses a separate rank diagnostic. | PSI and the domain classifier do not track AP; the EM estimate of the illicit share goes to 0 from step 43 while the true share is 0.3–11.8 %. |
| HV5 | **Supported** | Without set-up features LightGBM test AP falls from 0.21 to 0.03; without mechanism features it rises to 0.28. |

## HV1 / X1 — causal wallet features

Elliptic++ wallet rows: 367,472 labelled rows of 265,354 addresses. The
wallet class equals "the address ever touched an illicit transaction": at
each address's last row the causal label (illicit transaction so far)
agrees with the class for every address; at the first row only 153 illicit
wallets have no illicit transaction yet (`audit.json`).

Mean AP over 3 seeds (wallet label; std ≤ 0.026):

| Protocol | LGBM causal | LGBM lifetime | LGBM lifetime, no time | LGBM causal + lifetime | RF causal | RF lifetime |
|---|---|---|---|---|---|---|
| P1 random rows | 0.989 | 0.987 | 0.968 | 0.994 | 0.989 | 0.985 |
| P1b random addresses | 0.967 | 0.957 | 0.916 | 0.978 | 0.967 | 0.941 |
| P2 temporal rows | 0.716 | 0.426 | 0.381 | 0.767 | 0.628 | 0.311 |
| P3 temporal, first row per address | 0.555 | 0.277 | 0.271 | 0.609 | 0.532 | 0.218 |
| P5 temporal, new addresses only | 0.716 | 0.413 | 0.370 | 0.765 | 0.631 | 0.289 |

* Under P3 causal − lifetime = +0.277 (LightGBM) and +0.314 (RF): part 1
  holds. Under P1 the difference is +0.002 / +0.004, not < −0.02: part 2
  fails, so HV1 as written is not supported. The prediction that
  lifetime features owe their random-split score to information from the
  future is wrong in direction: they are worse features, and the random
  split hides how much worse.
* Post-hoc check (`causal_no_degree`, without transaction in/out degree,
  which is complete only once the outputs are spent): LightGBM AP 0.689
  (P2), 0.536 (P3), 0.690 (P5). The gain does not rest on the degrees.
* The causal label (sensitivity row) gives the same picture: P3 LightGBM
  0.575 causal vs 0.289 lifetime; P5 0.707 vs 0.398.

## HV2 / X2 — rolling origin

Elliptic, window = all past steps, test AP over the five test steps
(LightGBM/RF/MLP mean of 5 seeds, logistic regression 1 seed):

| Cut-off (test steps) | LightGBM | RF | MLP | Logistic |
|---|---|---|---|---|
| c20 (25–29) | 0.788 | 0.759 | 0.736 | 0.652 |
| c25 (30–34) | 0.980 | 0.989 | 0.839 | 0.689 |
| c30 (35–39) | 0.960 | 0.954 | 0.632 | 0.497 |
| c35 (40–44) | 0.819 | 0.808 | 0.763 | 0.485 |
| c40 (45–49) | 0.192 | 0.079 | 0.101 | 0.188 |

LightGBM per-step mean AP with 90 % bootstrap interval over steps: c30 0.960
[0.941, 0.977], c35 0.558 [0.232, 0.883], c40 0.328 [0.193, 0.443]. A tree
ensemble is first at every cut-off, mean Kendall τ between cut-off rankings
is 0.47 (min −0.33, c40 against the others: RF falls to last), best AP varies
5.2×. A2 (last 10 steps only) changes AP by at most 0.11 and does not
rescue c40 (LightGBM 0.132).

K4 test AP (incident days; 5 seeds; window = all):

| Split (test year, attacks) | LightGBM | RF | MLP | KAN | Logistic | Rule |
|---|---|---|---|---|---|---|
| t2024 (2024, 9) | 0.197 | 0.072 | 0.036 | 0.018 | 0.002 | 0.009 |
| t2025 (2025–26, 13) | 0.212 | 0.209 | 0.094 | 0.140 | 0.026 | 0.002 |
| t2026 (2026, 5) | 0.400 | 0.274 | 0.114 | 0.097 | 0.018 | 0.000 |

τ = 0.82 (min 0.73), best AP varies 2.0×: supported. With 5–13 test attacks
per split these are descriptive numbers, no tests (protocol).

## HV3 / X3 / X4 — thresholds and budgets

K4 t2025, alarms per day on the 14 quiet test days (a measure of
workload on a reference calendar) and recall on the 13 attacks, budget 1 alarm/day:

| Model | fixed on incident days: alarms, recall | fixed on quiet days: alarms, recall | top-k: alarms, recall |
|---|---|---|---|
| LightGBM | 8.3, 0.45 | 30.4, 0.58 | 1.0, 0.31 |
| RF | 7.1, 0.42 | 23.1, 0.57 | 1.0, 0.38 |
| MLP | 5.1, 0.35 | 16.0, 0.45 | 1.0, 0.23 |
| KAN | 2.7, 0.20 | 23.5, 0.51 | 1.0, 0.28 |
| Logistic | 5.1, 0.38 | 5.4, 0.38 | 1.0, 0.08 |

At 10/day the fixed threshold gives 37–68 alarms/day on quiet days. Five of
six models exceed 2× the plan at both budgets (the rule does not at 1/day,
it raises nothing): part 1 supported. Top-k keeps ≥ half the fixed recall for
all learned models except logistic regression at 1/day (0.08 vs 0.38):
part 2 not supported as written. Even the threshold set on the quiet validation days (2024) is exceeded
16–30× on the quiet test days of 2025–26 by the four non-linear models, so
the excess comes from the change between years, not from the difference
between incident and quiet days.

Elliptic (budget as share of all transactions of the step, mean over the 25
test steps): fixed thresholds give 0.4–1.7× the plan; the tree ensembles
under-alarm at 1 % (achieved/planned 0.59 for LightGBM, 0.44 for RF; below
half the plan in 68 % and 79 % of the steps), logistic regression
over-alarms 1.6× at both budgets and the MLP 1.4× at 1 %. No
model exceeds 2× at both budgets: part 1 not supported. Top-k vs fixed recall:
median ratio 1.05, minimum 0.59 using the ratio of unweighted mean step recalls.
Part 2 depends on aggregation. The pooled ratio for logistic regression at 1%
is 89/216 = 0.412 (TV17). The rolling quantile over
the previous 3 steps sits between the two.

## HV4 / X6 — label-free monitors

Elliptic, LightGBM seed 0, Spearman ρ with step AP over 25 test steps:
PSI median 0.17, domain-classifier AUC −0.10 (it is 1.000 at every step, so
it carries no information), mean score 0.54, EM-estimated illicit share 0.73.
The EM estimate follows the true share well (ρ = 0.88) until step 42. From
step 43 on it is below half the true share at every step and reads 0.000 at
steps 43 and 45–48 while the true share is 0.3–11.8 % and AP falls to
0.03–0.10 at steps 43–45.
A dashboard would read "fewer illicit transactions" when the detector has
stopped seeing them.

K4, incident test days of t2024–t2026, Spearman ρ with the (negated) median
attack rank: PSI 0.07 in absolute value, mean score 0.37, share above the
1/day threshold 0.33. PSI is 0.32 on quiet days and 0.39 on incident days.

## HV5 / A3 — set-up vs mechanism features (K4 t2025)

| Model | full | without set-up | without mechanism |
|---|---|---|---|
| LightGBM | 0.212 | 0.029 | 0.281 |
| RF | 0.209 | 0.020 | 0.156 |

Set-up = nonce, gas_used, to_created_today, n_contracts; mechanism =
has_flash, n_flash, flash_to_pool, max_price_move, net_price_move, n_pools.
The learned detectors find attackers by how they prepare (fresh contract,
low nonce, high gas), not by the price manipulation itself.

## X5 — tuned graph neural networks

GraphSAGE, Optuna TPE, 40 trials on the validation steps of T1 (run
`results/transactions/tv5_sage_20261030`). Best trial 31: AF features,
hidden 256, 3 layers, dropout 0.45, lr 0.013, validation AP 0.961. Refit on
5 seeds (validation AP 0.955 mean):

| Period | AP mean (std) | F1 mean |
|---|---|---|
| test (35–49) | 0.522 (0.078) | 0.564 |
| before shutdown (35–42) | 0.624 (0.094) | 0.633 |
| after shutdown (43–49) | 0.036 (0.001) | 0.024 |

Tuning raises validation AP but not test AP: the default GraphSAGE gave
0.569 on the same split, LightGBM 0.801. The validation steps sit before the
test period, so a better validation score buys nothing in the next period.
GAT (run `results/transactions/tv5_gat_20261031`, 40 trials with five
resumptions; interrupted trials discarded): best trial 42, AF features,
hidden 32, 2 layers, dropout 0.33, lr 0.028, validation AP 0.918; refit on
5 seeds: validation AP 0.893, test AP 0.545 (std 0.054), AP 0.641 before and
0.054 after the shutdown (default GAT: test AP 0.501).

Tuning moves GraphSAGE by −0.05 and GAT by +0.04 test AP, both within two
seed standard deviations; both stay 0.25–0.30 below LightGBM (0.801), and
every model has F1 ≈ 0.02 after step 43. Tuning does not change the RQ2 order.

## Round 2 (protocol: docs/PROTOCOLS_TV.md, "Round 2")

### X1c / HV6 — future vs representation (run `results/transactions/tv1_20261030_x1`, set `causal_full`)

LightGBM test AP, mean of 3 seeds:

| Protocol | causal | causal_full | lifetime | future effect | representation effect |
|---|---|---|---|---|---|
| P1 random rows | 0.989 | 0.992 | 0.987 | −0.003 | 0.005 |
| P2 temporal rows | 0.716 | 0.688 | 0.426 | 0.028 | 0.262 |
| P3 temporal addresses | 0.555 | 0.548 | 0.277 | 0.007 | 0.271 |
| P5 new addresses | 0.716 | 0.683 | 0.413 | 0.033 | 0.270 |

RF: future effect 0.049 (P3), −0.008 (P2), 0.001 (P5). **HV6 not supported**
(P3 future effect 0.007 < 0.05; the P1 part holds). The lifetime features are
weak under a temporal split because of what they aggregate, not because they
see the future.

### X6b — EM population, positive control, assumption (run `results/transactions/tv8_20261103_222347`)

* (a) On all transactions of a step the EM estimate does not go to zero after
  step 43: cut-off 35, mean over steps 35–42 / 43–44: all 0.155 / 0.097,
  labelled 0.093 / 0.002, true (labelled) 0.102 / 0.016. The value on all
  transactions cannot be checked (unlabelled truth unknown).
* (b) Positive control (cut-offs 25, 30; 50 draws): median absolute error
  0.002, 0.003, 0.008, 0.012, 0.015 at shares 1, 2, 5, 10, 20 % — EM works at
  every share (limit 0.25 × share).
* (c) Domain AUC: illicit 35–42 vs 43–49 1.000, licit control 1.000, illicit
  35–38 vs 39–42 1.000. The test is saturated (Elliptic features identify the
  period); rule not met; no claim of a measured p(x|y) change.

### A3b — preparation vs execution, frozen check (run `results/kan/tv9_20261103`)

| Model | full | no preparation | no execution | frozen, preparation swapped |
|---|---|---|---|---|
| LightGBM AP / median day rank | 0.212 / 6.4 | 0.040 / 12.2 | 0.162 / 10.6 | 0.063 / 362 |
| RF AP / median day rank | 0.209 / 4.9 | 0.169 / 24.7 | 0.150 / 12.2 | 0.035 / 94 |

Top-10 recall, frozen: LightGBM 0.62 → 0.28, RF 0.66 → 0.32. A dependence
test, not an evasion experiment.

### X4b — alarms by stratum (same run, seed 0)

At 1 alarm/day every quiet-day alarm of every model and both fixed
thresholds comes from the complete flash stratum (LightGBM 8.8 / 28.8, RF
7.4 / 20.9, logreg 5.1 / 5.4 per day for incident / quiet thresholds); none of
the 42,000 sampled quiet-day background rows is above the threshold. These are
lower bounds; the 90 % Clopper–Pearson upper bound for the background is 123
alarms/day (1.72 M background tx/day). The bootstrap interval is zero-width in
such cells. One sampled row adds 23.6/day (logreg, budget 10, incident
threshold; bootstrap 24–119 total); two rows add 90.6 per incident day
(LightGBM, quiet threshold).

### X7 — fully processed Ethereum days (run `results/kan/tv11_20261104`, seed 0)

All 22 quiet days were extracted in full (every successful transaction; 0.99–2.53 M per test day,
mean 1.73 M) and scored; two 7-day windows without an incident within ±3 days (2025-10-02..08,
2026-07-10..16) were added for the sequential rule. Scores cached in `data/derived/k4_full/scores/`
(git-ignored, rebuilt by `scripts/tv11_full_days.py`).

Quiet test days (14), exact alarms/day (sample estimate):

| model | b1 incident | b1 quiet | b1 full-2024 | b10 incident | b10 quiet | b10 full-2024 |
|---|---|---|---|---|---|---|
| LightGBM | 9.7 (8.8) | 36.6 (28.8) | 1.5 | 83.2 (52.0) | 197.7 (95.8) | 17.4 |
| RF | 8.6 (7.4) | 29.7 (20.9) | 0.4 | 92.7 (48.7) | 92.7 (48.7) | 7.5 |
| logreg | 5.9 (5.1) | 6.5 (5.4) | 6.5 | 74.6 (47.8) | 6.5 (5.4) | 22.9 |

- At b1 the sample is close (background adds ≈1/day); at b10 it underestimates by up to half.
  HV3(a) holds on exact counts with a larger margin.
- A weighted sample cannot place a threshold for a budget below one row's weight (~500); the
  quiet-day rule refit on 8 full 2024 days keeps the budget for trees, not for logreg.

Windows (12 days, first day of each window = history only), mean (max) alarms/day:

| model | b1 incident | b1 full-2024 | b1 sequential | b10 incident | b10 full-2024 | b10 sequential |
|---|---|---|---|---|---|---|
| LightGBM | 8.9 (16) | 1.6 (5) | 1.6 (6) | 68.7 (132) | 14.4 (31) | 10.8 (17) |
| RF | 6.2 (30) | 0.3 (2) | 2.2 (7) | 56.8 (107) | 4.8 (25) | 11.9 (24) |
| logreg | 7.1 (18) | 7.5 (19) | 3.7 (13) | 50.0 (132) | 24.0 (52) | 13.7 (33) |

- Sequential rule (b-th highest score over the previous 7200 blocks, updated every 300 blocks):
  >2× budget on 2–6/12 days at b1, ≤1/12 at b10. Label-free and real-time.
- No attacks in these days: alarm load only, recall of the sequential rule not measured.

## Round 3 (fixed 2026-12-20; run `results/kan/tv12_20261220`)

Protocol: `docs/PROTOCOLS_TV.md`, round 3, committed with `window_inventory.csv` before any
count. Frozen seed-0 models and thresholds of X7; nothing refitted. Check: 2025-02-01 reproduces
its X7 alarm counts exactly (12/12 cells, `check_2025-02-01.csv`).

**X8a, attack days** (`attack_detection*.csv`, `attack_day_workload.csv`). Each of the 13 test
attacks of t2025 in its fully processed day, two full history days before it. Full-day attack
scores equal the K4 sample scores (max abs diff 0.0); the sequential history lies inside the
processed blocks for every attack.

| model | b | detected: incident / full-2024 / sequential | other alarms on attack day: incident / full-2024 / sequential |
|---|---|---|---|
| LightGBM | 1 | 5 / 4 / 3 | 13.5 / 3.1 / 0.7 |
| RF | 1 | 6 / 1 / 3 | 4.3 / 0.4 / 1.5 |
| logreg | 1 | 5 / 5 / 4 | 8.8 / 9.4 / 6.4 |
| LightGBM | 10 | 8 / 6 / 6 | 141.5 / 21.4 / 10.9 |
| RF | 10 | 10 / 6 / 8 | 92.8 / 3.7 / 12.3 |
| logreg | 10 | 7 / 5 / 5 | 71.7 / 24.9 / 14.5 |

- The sequential rule never detects an attack that the incident-day threshold misses; the
  incident-day threshold pays for its recall with 72–142 other alarms per attack day at b10.
- At comparable load (full-2024 vs sequential): equal for LightGBM and logreg at b10, one fewer
  at b1, RF +2 at both budgets. 3 of 13 attacks are missed by every model, rule and budget.

**X8b, 14 new windows** (`day_counts.csv`, `window_summary*.csv`; 98 evaluation days,
0.97–3.60 M transactions per day). 39 calendar candidates: 21 excluded for an incident within ±3
days, 4 for overlap with the X7 days, none for missing data. All sequential rows have verified
history; denominators are equal for both policies on every day. Full-2024 fixed vs sequential,
seed 0, totals over 98 days:

| model | b | MAE fixed → seq | days > b | days > 2b | excess above b | shortfall below b | max/day | windows MAE better / worse |
|---|---|---|---|---|---|---|---|---|
| LightGBM | 10 | 16.1 → 4.6 | 37 → 45 | 26 → 7 | 1250 → 270 | 330 → 178 | 166 → 29 | 13 / 0 |
| RF | 10 | 10.3 → 6.1 | 14 → 56 | 11 → 14 | 371 → 411 | 639 → 182 | 92 → 46 | 12 / 2 |
| logreg | 10 | 19.3 → 6.0 | 66 → 59 | 38 → 15 | 1715 → 494 | 174 → 97 | 359 → 46 | 14 / 0 |
| LightGBM | 1 | 2.6 → 1.4 | 36 → 35 | 26 → 18 | 214 → 109 | 43 → 31 | 36 → 24 | 10 / 4 |
| RF | 1 | 1.4 → 1.4 | 9 → 33 | 7 → 16 | 63 → 94 | 77 → 38 | 19 → 25 | 7 / 7 |
| logreg | 1 | 8.3 → 5.4 | 65 → 66 | 57 → 48 | 793 → 514 | 19 → 17 | 57 → 36 | 10 / 3 |

- The sequential rule removes the large overloads (days > 2b, maximum, excess) for LightGBM and
  logreg. For RF, whose full-2024 threshold mostly under-alarms, it trades shortfall for more
  days above budget and slightly more excess: a lower MAE is not the same as less overload.
- The fixed LightGBM threshold drifts between years (b10 MAE 6.7 in 2025 windows, 28.7 in 2026),
  the sequential one does not (3.9, 5.5).
- No known incident on these days: workload only, not recall or false-positive rate. Seed 0, one
  calendar grid; descriptive.

## Round 4 (fixed 2026-12-21; run `results/kan/tv13_20261221`, Elliptic runs `results/transactions/tv2_20261221_{local,tx}`)

Protocol: `docs/PROTOCOLS_TV.md`, round 4, committed before its runs (de7e879; X9e change f96370e
before the `tx` run). Frozen seed-0 K4 models; nothing of rounds 1-3 is changed.

**X9a, matched-load curves** (`curves_*.csv`, `matched_load_pairs.csv`, `fig_matched_load.pdf`).
Reproduces the round-3 counts exactly at b = 1, 10 (all 1,176 X8b rows and all X8a detections).
Loads matched on the 98 X8b days (no attack used): in 30 pairs (3 models x 10 fixed budgets) the
sequential rule detects more of the 13 attacks in 18, as many in 10, fewer in 2 (logreg b1, RF
b50); summed: 32 sequential-only vs 5 fixed-only detections. At the same nominal b = 10: same
attacks for LightGBM (6) and logreg (5) with other alarms over the 13 days 278 -> 142 and
324 -> 189; RF 6 -> 8 attacks, other alarms 48 -> 160.

**X9b, resampling the two-stratum sample on the 14 X7 days** (`resample_*.csv`; 1,000 draws per
day; the 13 lost X7 day caches were re-extracted and reproduce the X7 n_tx and exact counts).
Mean of the 14-day total within 4 % of the exact count in all 12 cells; skewed: at b10
fixed_incident the total is below the exact count in 49 / 66 / 57 % of draws (LightGBM / RF /
logreg), 5-95 % range 0.3-0.6 to 1.8-2.1 x exact, mean probability of a wrong pass on an
over-budget day 0.28 / 0.15 / 0.30. The original sample's 36-48 % shortfall is a typical
outcome, not a systematic bias; 2025-04-20 logreg: sample 331 vs exact 190.

**X9c, ledger** (`ledger.csv`, 165 days). AWS block ranges contiguous; consecutive processed days
continuous (139 pairs); no scored transaction outside the day's blocks; 3.6 blocks per day
without a scored transaction, all with zero transactions except one block with one transaction
(2025-01-24).

**X9d, broader incident list** (`broad_*.csv`). 360 dated mainnet PoCs (304 dates) vs the
reference list of 146 entries (mainnet + flash loan + linked tx; 127 dates). Windows kept: 6 of
14; on them b10 MAE fixed -> seq: LightGBM 18.95 -> 4.38, RF 12.76 -> 6.38, logreg 31.24 -> 6.36.
13 of the 14 X7 test quiet days also pass the broad list.

**X9e, Elliptic feature control** (LightGBM 5 seeds, logreg, all-past window; some early parts of
the `local` run were fitted with 4 threads, the rest with 1). Period AP LightGBM, cut-offs 20-40:
AF+NB 0.788 / 0.980 / 0.960 / 0.819 / 0.192; local (93) 0.783 / 0.975 / 0.947 / 0.795 / 0.115;
transaction-scoped (20) 0.659 / 0.452 / 0.852 / 0.226 / 0.083. Step 43-45 collapse with every
set; PSI vs step AP rho (AF+NB / local / tx) 0.17 / -0.06 / 0.21; EM (labelled) 0.73 / 0.78 / 0.25.

**X9f, audits.** (i) `incident_mapping.csv`: 40 entries, 42 linked, 40 found from 38 entries
(UwULend second and HANAToken none, vETH three); test 2025-26 13:13. (ii)
`results/transactions/tv13_wallet_audit`: 347,569 of 1,268,260 wallet rows repeat an
(address, step) pair (labelled: 76,053); X1 audit "153" = rows, 108 unique addresses; P3: 4,872
of 4,889 positive addresses already have a labelled illicit tx at the scored step; P1 test has
4,149 repeated rows.

**Post hoc** (chosen after results): queue (capacity 10/day, reset per window) max end-of-week
backlog fixed -> seq 556 -> 64, 157 -> 54, 578 -> 79; weeks with backlog 8 -> 12, 5 -> 13,
13 -> 14. Without the two LightGBM burst weeks (w20260202, w20260817): b10 MAE 7.12 -> 4.61.

## Round 5 (exploratory, written 2026-12-21 after all data were seen; run `results/kan/tv14_20261221`)

Protocol: `docs/PROTOCOLS_TV.md`, round 5 and the X9b correction note (8b1fb9c). No hypotheses.
A second external review recomputed these numbers from the released aggregates; all agree.

**X10a, transfer of matched pairs.** X9a reproduced (18/10/2; median gap 11.0 %; 13 of 30
within 10 %; in 14 of 18 wins the sequential rule also has more other alarms on attack days;
tolerance 5 / 10 / 20 %: 2 / 13 / 23 pairs, 1/1/0, 7/5/1, 14/8/1). Pairs formed on 2025
(56 days): median gap 10.8 % (15 within 10 %) -> 49.4 % on 2026 (42 days), 0 within 10 %;
sequential load lower in 29 of 30; on the 5 attack days of 2026: 4/20/6, all gains from
2026-07-01. Expanding history: median 33.1 %, 4 within 10 %, 4/23/3. Full grid (300 pairs):
10 %: 15 in 2025, 14 in 2026, 0 in both; min worst-year gap LightGBM 48.8 %, RF 37.2 %,
logreg 13.1 %; leave one window out: 0-3 pairs (0 in 9 of 14).

**X10b, budget chosen for a capacity of ten.** Chosen on 2025: LightGBM fixed b10 / seq b7
(2025 means 7.07 / 7.02) -> 2026 mean 35.8 / 9.0, days > 10 25 / 15, excess 1,144 / 98,
attacks 3 / 3 of 5, other alarms 228 / 54. RF b20 / b7: 19.0 / 9.0, attacks 3 / 2. logreg
b1 / b3: 10.2 / 7.4, attacks 3 / 2 (both miss 2026-03-15). Expanding: fixed 2026 mean 25.0
(LightGBM), 14.4 (RF), 10.2 (logreg, infeasible on 5 of 11 decisions).

**X10c, review capacity (b = 10).** c* = max over final segments of the mean arrival. Weeks
with backlog at c = 10: 8 -> 12, 5 -> 13, 13 -> 14; max end-of-week backlog 556 -> 64, 157 -> 54,
578 -> 79 (RF max within week 178 fixed); capacity for 13 of 14 weeks 90 -> 25, 25 -> 26,
79 -> 46, for 14 of 14 109 -> 27, 33 -> 34, 359 -> 46. LightGBM capacity clearing all 2025
weeks (19 / 17) clears 2 / 4 of 6 weeks of 2026. Leave one window out keeps the direction of
MAE, total alarms and days > b for every model.

**X10d, analytic sampling risk (X7 test days).** P(wrong pass) = P(X <= floor((b-L) n/N)).
Threshold I, b10, n = 3,000: mean over overloaded days 0.28 / 0.15 / 0.30 (LightGBM / RF /
logreg; X9b simulation agrees); F: 8 / 1 / 9 days over, 0.12 / 0.00 / 0.09. 2025-04-20
LightGBM I: L = 0, K = 16, N = 990,126; n = 100,000 still 0.51. Stop at the (b+1)-th alarm
in random order: 11 / 10 / 4 % of the rows of the 14 days under I, 35 / 94 / 29 % under F.
One-look certification with zero hits at alpha 0.05 (L = 0, b = 10): 23.8 % of the background.

**X10e, attack days (b = 10).** LightGBM: 91 of 136 avoided other alarms on 2026-03-02;
without it 24.9 % instead of 48.9 %; 2025 alone 50 -> 70. logreg: lower on 10 of 13 days,
leave-one-out 34.8-44.9 %. Never detected at b in {1, 10} by F or S: 4 dates; over the
whole grid: 2025-02-11, 2026-04-20.

**Other checks for the manuscript.** Elliptic AF+NB uses 165 features (time step
excluded). Cut-off 35, steps 40-42 vs 43-44: LightGBM AP 0.887 -> 0.064 (AF+NB),
0.862 -> 0.062 (local), 0.386 -> 0.042 (tx); EM 9.25 -> 0.18 %, 9.66 -> 0.12 %, 7.76 -> 11.77 %;
true share 10.20 -> 1.63 %. A3/A3b: no set-up < no mechanism in 5/5 seeds for both models;
no preparation < no mechanism in 5/5 LightGBM, 2/5 RF. GNN post-43 AP: tuned GAT 0.054,
SAGE 0.036, LightGBM AF+NB 0.042. None of the eight 2024 calibration days passes the broad
incident list at +-3 days.

## Limits

* K4 has 40 attacks and 5–13 per test split; all K4 numbers are descriptive.
* Elliptic labels cover about 23 % of transactions; budgets are shares of
  all transactions, recall is measured on the labelled ones.
* The causal features use the Elliptic++ transaction table; Elliptic++
  wallet labels are themselves derived from transaction labels (audit
  above), so the wallet task is close to "has this address been in an
  illicit transaction yet".

## Round 6 (calendar before the pilot, plan recorded after the pilot, run `results/kan/tv15_20261221`)

Six new seven-day windows on the continued X8b grid (evaluation weeks from 2026-09-28 to
2026-12-13, 42 evaluation and 12 history days, 1.50-2.09 million successful transactions per
day), frozen seed-0 models and thresholds of rounds 3-5. No day is missing. On 2026-09-28 the
fixed threshold F raises 154 (LightGBM), 200 (RF) and 18 (logistic regression) alarms at ten
per day, the counts reported independently for that day before this run.

* **X11a, F vs S at ten per day.** Mean absolute deviation from the budget, F to S: LightGBM
  31.2 to 6.1, RF 29.1 to 10.5, logistic regression 56.7 to 9.9; S is lower in 6 of 6 windows
  for every model. Days above the budget: 41 to 17, 28 to 26, 41 to 27 of 42; above twice the
  budget 28 to 5, 16 to 7, 30 to 12. Largest day 170 to 52, 226 to 130, 427 to 103. Total
  alarms 1,718 to 508, 1,545 to 692, 2,799 to 713. The shortfall rises (6 to 85, 48 to 84, 2
  to 62). Queue at c = 10: every window ends with a backlog under both rules; the largest
  end-of-window backlog falls from 274 to 38, 347 to 125 and 951 to 128, and the capacity that
  clears every window from 64 to 20, 64 to 28 and 427 to 29 per day. At one per day S is lower
  in 6, 5 and 6 of 6 windows (MAE 4.6 to 1.0, 3.8 to 1.5, 18.7 to 9.2).
* **X11b, transfer.** The 30 pairs formed on 2025: median gap 74%, 0 within 5 / 10 / 20%; in
  all 30 the sequential member of the pair has the lower load. The 2025 capacity choices
  (mean load at most 10 on 2025): F gives 40.9 (LightGBM b = 10), 68.0 (RF b = 20) and 19.7
  (logistic b = 1) per day; S gives 8.8 (b = 7), 12.2 (b = 7) and 10.8 (b = 3). Only the
  LightGBM sequential choice stays within ten per day on average.
* **X11c, traffic.** Successful transactions per day: 1.40 million (2025 X8b windows), 2.31
  million (2026 X8b), 1.86 million (new weeks). F alarms per million transactions at b = 10:
  LightGBM 5.1, 15.5, 22.0; RF 3.3, 4.7, 19.8; logistic 17.5, 11.9, 35.8. The rise of the
  fixed-threshold load on the new weeks is therefore not a volume effect. S stays at 5.0-9.1
  per million.
* **Sensitivity, updated incident list.** The repository list (DeFiHackLabs checkout of
  2026-10-21, 146 entries) is clear of all six windows (+-3 days). A checkout of 2026-12-18
  (155 entries) has incident dates near five of them; only the window of 2026-09-28 passes.
  On that window S is lower than F for all three models at ten per day (MAE 34.0 to 9.4,
  32.6 to 22.7, 9.9 to 3.1). The incident transactions of the new entries are not removed
  from the stream of the other windows.

Reading: the X8b direction (S closer to the budget, lower worst day, lower capacity) holds on
weeks that no earlier round used, and more strongly, because F drifts further from its
budget. The pair-transfer failure of X10a also holds: 2025 load matches do not carry over.
S still exceeds the budget on 17-27 of 42 days, so it is a better default, not a cap.

### Round 6, post hoc checks (run `results/kan/tv16_20261221`)

All figures below were also obtained in an independent re-implementation from the raw AWS
tables (2,520 daily counts identical; the scores of 2026-10-15 identical for LightGBM and RF
and within 6e-11 for logistic regression).

* **Without the pilot week** (35 days, five windows), b = 10, MAE F to S: LightGBM 30.6 to
  5.5, RF 28.4 to 8.0, logistic 66.1 to 11.3; S lower in 5 of 5 windows for every model. In
  the pilot week without its pilot day RF has 6.33 (F) and 6.50 (S).
* **Overloaded days at b = 10, F to S:** X8b 98 days 37 to 45, 14 to 56, 66 to 59 (LightGBM,
  RF, logistic); later 42 days 41 to 17, 28 to 26, 41 to 27; sum over 140 days 78 to 62, 42
  to 82, 107 to 86. The rise for two models belongs to the X8b calendar only.
* **Single windows.** The later windows are not uniformly the worst for F: X8b windows of
  2026-02-02 (LightGBM, MAE 79.4) and 2025-12-08 (logistic, 82.6) exceed every later LightGBM
  window and five of the six later logistic windows. The period means are higher on the later
  weeks. For RF in the week of 2026-10-12, S raises the overloaded days from 2 to 5 and the
  end backlog from 12 to 15.
* **Capacity carried over from 2025** (X10b choices; c* that cleared every 2025 window):
  LightGBM S7 c* 10 in 2025, later mean 8.76, backlog in 3 of 6 later weeks at c = 10 (largest
  9), c* 15 on the later weeks, largest day 38. F10 19 / 6 of 6 / 64 / 170; RF F20 28 / 6 / 120
  / 381, S7 15 / 2 / 22 / 109; logistic F1 53 / 0 / 50 / 125, S3 30 / 0 / 24 / 76.
* **Ties at the sequential threshold** (b = 10, inclusive comparison as in every primary
  result): logistic regression 231 of 713 alarms lie exactly at the threshold, 217 of them at a
  threshold of 1.0 (saturated scores); a strict comparison lowers its overloaded days from 27
  to 19 (RF 26 to 25, 39 ties; LightGBM 17, no ties). On 2026-12-11 all 29 logistic alarms lie
  at a threshold of 1.0. The logistic result depends on how ties at a saturated score are
  broken.

## Release checks (2026-12-22, post hoc)

The [release guide](TV_RELEASE_0.9.0.md) gives commands and data boundaries.
The replay of the six later weeks covers 98,793,364 successful transactions
over 54 dates, including 12 days of history. All 2,520 daily workload cells
agree with the original run.

### TV16. Equality at the cutoff

At b = 10 the weekly MAE of S is lower in all six weeks for all three models
under either convention applied to both policies. Strict comparisons change
the number of sequential alerts from 713 to 482 for LR and from 692 to 653
for RF. Overloaded days change from 27 to 19 and from 26 to 25, respectively.
LightGBM stays at 508 alerts and 17 overloaded days. For the LR budget of
three chosen on 2025 data, 385 of 452 alerts equal the threshold. A strict
comparison leaves 67 alerts and increases days without alerts from one to 22.
The later windows provide no measurement of the change in attack recall.

With a separate LightGBM budget of seven selected on 2025 data, S averaged
8.76 alerts per day. At ten reviews per day, three of the six weeks ended with
open tasks. Closing every week required 15 reviews per day and closing every
day required 38 on this calendar, assuming an empty queue at each week's start.

### TV17. Score representation and recall

On the sampled K4 attack days, three LR targets shared the highest probability
in groups of 2, 16 and 36 unit-weight transactions. Stable top-1 selected the
attack on 1 July 2026. Ranking by the linear predictor selected the attack on
26 June 2025. Both recovered one of 13 attacks against five for I, a ratio of
0.20. The expected top-1 recall under independent uniform permutations is
(1/2 + 1/16 + 1/36)/13 = 0.0454. The conditional probability of recovering
all three is 1/1152. This calculation describes ties on these fixed data.
At k = 10 the two rankings recovered eight and seven attacks, respectively.

On the 13 full attack days, the sets flagged at b = 10 by F and S coincided
for LightGBM (six) and LR (five). RF shared six and added two under S.
On Elliptic, LR at 1% retained 0.5872 of fixed recall as a ratio of two means.
Ten of 25 denominators vanish. The mean over the 15 defined ratios is 0.6477
and pooling detections gives 89/216 = 0.4120. Only the first two summaries
exceed 0.5. We report the aggregation convention alongside the result.

The sign of the EM prevalence error across feature sets is an additional
observation. HV4(a) specified AP. The K4 negative within-day rank comparison
is a separate diagnostic. Under P3 on Elliptic++, the full-history variant
keeps the send/receive counts at the current step. The small gap 0.555 vs
0.548 describes this change of cumulative features. The effect of restricting
the original 55 features to their observed prefix remains unknown.

## TV18. Review sensitivity checks (2026-12-22, post hoc; run `results/kan/tv18_20261222`)

Seed 0, b = 10. The replay first reproduces the published daily counts of F and S on all 140 days.

* **Calibration days of F.** Leaving out one of the eight 2024 reference days: later-week mean load
  LightGBM 34.6–39.8 (all days 40.9), RF 34.4–35.1 (36.8), LR 64.7–67.7 (66.6) for seven days;
  without 2024-10-19 it is 73.4, 174.6 and 71.9. Screened days: LightGBM 17.3–18.9 (19.4), RF 6.8–6.9
  (7.3), without 2024-10-19 41.0 and 45.0. The tail of F rests on one reference day for the trees.
* **History of S.** 3,600 / 10,800 blocks with the per-history budget scaled to 5 / 15. Later-week MAE
  LightGBM 4.7 / 6.5 (7,200: 6.1), RF 8.8 / 11.1 (10.5), LR 9.8 / 10.1 (9.9); F 31.2, 29.1, 56.7.
* **Peak vs final backlog** at c = 10 differ only for RF with F (352 vs 347 later, 178 vs 157 screened)
  and S LightGBM later (44 vs 38).
* **Priority review on attack days** (at most ten reviews per day, highest score first, backlog from the
  previous day): attacks reviewed on their own day LightGBM 5/6 under both rules, LR 3/5 under both,
  RF 5/6 (F) and 7/8 (S); alerts deferred at the end of the attack days 332 → 58, 421 → 164, 13 → 109.

## TV19. Joint sensitivity and monitor checks (2026-12-22, post hoc)

At ten alerts per day all three S histories beat all nine F calibrations
in weekly MAE for all three models on each of six later weeks. The closest
case was RF in the week of 12 October 2026, 39/7 for the best F vs 31/7
for the worst S. On the screened weeks the criterion held in 6/14 weeks
for LightGBM, 8/14 for RF and 12/14 for LR. Shared observations and repeated
thresholds make these comparisons dependent.

The direction for overload frequency can change. On the 98 screened days
LR exceeds ten alerts on 66 days with F and on 73, 59 and 60 days with S
at 3,600, 7,200 and 10,800 blocks. To clear at least 13 of 14 weeks, the
minimum daily capacities for F → S (7,200) are 90 → 25 for LightGBM,
25 → 26 for RF and 79 → 46 for LR. Capacity counts tasks, not analyst hours.

Omitting EmptySetReserve (24 July 2025) leaves both rules with the same six
flagged targets for LightGBM and five for LR. Other alerts change by −51.5%
and −41.5%. RF flags seven instead of five, with 99 extra other alerts.
These results describe a selected cohort of 12 attacks.

On 20 distinct K4 dates with 22 targets, restricting the evaluation sample
to background shifts the mean daily median PSI from 0.361678 to 0.037902.
The rank correlations are −0.2105 and +0.0323. The EM positive control
meets the error criterion at all five pooled shares. It exceeds the limit
in 15 of 50 step-by-share cells. This does not isolate a cause of EM error.
See [monitor definitions](TV19_MONITORS.md) and [release guide](TV_RELEASE_0.9.1.md).
