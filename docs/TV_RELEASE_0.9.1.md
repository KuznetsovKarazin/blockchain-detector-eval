# Reproducing the full-day audit in v0.9.1

This release includes the original TV18 sensitivity run and a new offline
analysis, TV19. Both are post hoc. The six later weeks measure workload.
The 13 selected attack days support a separate descriptive comparison.
There is no new estimate of recall on unseen attacks.

## Check a clean release archive

Use a fresh extraction with LF line endings on Linux x86-64 and CPython
3.12.16. Run the following from the repository root. Only installation
requires network access unless the wheels are cached.

```sh
python3.12 -m venv .venv
.venv/bin/python -m pip install -r requirements-tv.txt
.venv/bin/python scripts/verify_tv_release.py
```

This command retains the [TV15–17 verification](TV_RELEASE_0.9.0.md),
including the 2,520 X11 daily counts, 30 cutoffs, TV17 logistic refit and
15 TV16/17 CSVs. It also checks the TV18 source digest, five recorded inputs
and four CSVs, then regenerates all 15 TV19 CSVs in a temporary directory.
The new tables are checked byte for byte. For the six monitor tables only,
the verifier reports any byte differences and tolerates numeric round-off
(relative 1e-12, absolute 1e-14). Archived bytes always have to match the
recorded hashes. The manifest binds the scripts to their inputs and outputs.
The release checksum list includes the earlier 40-file checksum list.

To keep the regenerated TV19 tables, use a new directory.

```sh
out=$(mktemp -d)
.venv/bin/python scripts/tv19_reproduce.py --output "$out"
diff -u results/tv19_20261222/manifest.json "$out/manifest.json"
sha256sum -c results/TV_0.9.1_SHA256SUMS.txt
sha256sum -c results/kan/TV_0.9.0_SHA256SUMS.txt
```

## What can be checked without private caches?

| Calculation | Evidence and output under results/tv19_20261222 |
|---|---|
| F fitted on all eight 2024 reference dates and each subset of seven | 27 thresholds recomputed from the upper scores in TV15, in replay/fixed_cutoffs.csv |
| X11 for three models, nine fixed fits and three sequential histories | 42 × 3 × 12 = 1,512 counts reconstructed from score tails, in replay/x11_counts.csv |
| Two primary policies on both calendars | 840 TV18 cells checked against TV12 and TV15 on 140 dates |
| Joint weekly MAE comparison | 60 rows in workload/weekly_robustness.csv and six rows in workload/robustness_summary.csv |
| Overload, capacity, peak and end backlog | 72 rows recalculated from all 5,040 daily counts, in workload/sensitivity.csv |
| Attack-day exclusions, including 24 July 2025 | TV12 flags and other alerts at b = 10, in workload/attack_exclusions.csv |
| Priority review | 78 TV18 rows checked for TV12 agreement, queue balance and rank/quota consistency, in workload/priority_balance.csv |
| Resampling and exact overload risk | TV13 vs TV14 probabilities in workload/sampling_check.csv |
| K4 features, dates, PSI and step-level EM control | Six tables in monitors/ from the archived parquet file, ranks and 2,500 resampling draws |
| Required full-score inputs | tv18_score_inventory.csv lists 227 distinct dates and the 62 NPZ digests available in TV15 |

For a detailed interpretation see [workload checks](../results/tv19_20261222/workload/README.md)
and [monitor checks](TV19_MONITORS.md). The within-week MAE target is ten
alerts per day. Histories of 3,600, 7,200 and 10,800 blocks use ranks 5,
10 and 15. Thresholds update every 300 blocks. The replay verifies that
discarded scores cannot affect either the cutoff or the inclusive count.
An incomplete history or an ambiguous omitted value fails the check.

The strict criterion compares the best of nine fixed calibrations with
the worst of three sequential histories within the same model and week.
It holds in 18/18 later and 26/42 screened model–week combinations. These
comparisons share data. Frequency of overload can still increase, especially
under a shorter history. Weekly queues start empty and service follows arrivals.

## Provenance and full-cache option

The TV18 manifest at `results/kan/tv18_20261222/manifest.json` records
the v0.9.0 commit plus one untracked file. Its stored diff digest matches
the exact source now in `scripts/tv18_review_sensitivity.py` using the
untracked-file convention in `src/bal/utils/repro.py`. The original manifest
is unchanged. The TV19 manifest pins the input snapshot and script hashes.
TV18's score_dates field counts 140 evaluation and eight calibration days only.

The offline check uses the archived TV18 counts for the 98 screened days.
It cannot recover individual rankings on the attack days or reconstruct
the upstream Ethereum extraction. A full rerun needs eight calibration days,
14 × 9 screened-window days, 6 × 9 later-window days and 13 × 3 attack-episode
days. Each daily NPZ needs block, logreg, rf and lgbm. The attack date also
needs hash. A blank digest in the inventory means no TV15 digest is available.

For a new extraction use the full project environment, [source setup](DATA.md)
and the two pinned incident sources in the [original guide](TV_RELEASE_0.9.0.md).
The TV12 commands generate the 2024 calibration caches during setup. Use
an isolated checkout and fresh output directories to avoid overwriting runs.

```sh
work=$(mktemp -d)
mkdir "$work/tv12"
cp results/kan/tv12_20261220/window_inventory.csv "$work/tv12/"
python scripts/tv12_attack_days.py attacks --run "$work/tv12"
python scripts/tv12_attack_days.py windows --run "$work/tv12"
python scripts/tv15_new_windows.py extract
```

With a complete cache, run the original TV18 script in the full environment.

```sh
out=$(mktemp -d)
python scripts/tv18_review_sensitivity.py --scores data/derived/k4_full/scores --run "$out"
for table in results/kan/tv18_20261222/*.csv; do
    cmp "$table" "$out/$(basename "$table")" || exit 1
done
```

Each priority replay uses a separate three-day episode. Both queues start
empty on the preceding day at the later of its first scored block and the
first scored block two days earlier plus 7,200. Thus the preceding day can
be partial. S restarts the 300-block update grid on the first scored block
of the attack day, as in TV12. Each day, up to ten tasks are reviewed in
descending score order. Stable ties put carried alerts first. The reported
sum of end-of-day queue sizes includes carried work. A flagged target outside
the quota was unreviewed that day. Its eventual disposition is unknown.

Repeated extraction, full cache regeneration and queue re-ranking were not
part of the offline v0.9.1 verification.
