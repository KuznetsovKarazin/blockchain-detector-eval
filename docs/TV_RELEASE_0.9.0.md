# Reproducing the full-day audit in v0.9.0

This release adds the full-day experiments for the temporal validity study.
The evaluation weeks used for workload and the 13 labelled attack days used for
detection are different samples. No detection or false-positive rate is
estimated on the six later weeks.

## Offline check from a fresh release archive

Use Linux x86-64, Python 3.12 and the repository root as the working directory.
The commands below only write to a virtual environment and temporary outputs.
The first installation needs a package index or a local wheel cache.

```sh
python3.12 -m venv .venv
.venv/bin/python -m pip install -r requirements-tv.txt
.venv/bin/python scripts/verify_tv_release.py
```

The check validates the release hashes, compares the 12 original TV15 and six
original TV16 tables byte for byte with their audited copies and rebuilds the
15 TV16/TV17 CSVs in a temporary directory. Numeric replay comparisons allow
relative error 1e-12 and absolute error 1e-14. The TV17 logistic regression
refit additionally checks the published scores for all 13 targets and both
calibration thresholds. Do not pass Python's -O flag. Other library versions
can change the fitted probabilities and the ordering of ties.

With just the Python standard library, the following verifies the 2,520 counts
and writes the day-level comparison and 30 calibration thresholds.

```sh
python scripts/tv15_compact_replay.py --run /tmp/tv15-check
```

## Audit trail

| Folder under results/kan | Contents |
|---|---|
| tv12_20261220 | X8a attack-day flags and X8b incident-screened windows |
| tv13_20261221 | X9 comparisons, block checks, resampling, workload curves |
| tv14_20261221 | Exploratory X10 transfer, capacity, sampling and attack-day sensitivity |
| tv15_20261221 | Original X11 results, retained for comparison |
| tv15_20261222 | Rerun on 62 daily score caches and two pinned incident sources. The two incident commit IDs are in incident_lists.csv |
| tv15_replay_20261222 | Score tails, eight-day calibration, block totals and integrity metadata |
| tv16_20261222 | Clean reruns of tables and ties, 2,520 count checks, 120 workload sensitivity rows |
| tv17_20261222 | K4 logistic score representation, attack overlap and Elliptic recall aggregation |

The clean TV15 run used commit 003db38808ddef8135e0bb3458626c1437bc8f98.
TV16 and TV17 used 31fde6acd2a4e38020127352381c2a8eccbe9436. Dates in run
names are local European calendar dates. The manifests record UTC. The old
tv16_20261221 manifests record two different working-tree diffs and remain for
provenance. Both new TV16 manifests use one clean code commit and list SHA-256
input digests. The release checksums cover all 40 files in the four new folders.

## Inputs and exactness of the compact replay

X11 uses six seven-day windows spaced 14 days apart, with two history days
per window. There are 78,120,272 scored transactions on the 42 evaluation days
and 20,673,092 on the 12 history days. F is calibrated on eight separate 2024
days. S is updated every 300 blocks from the preceding 7,200 blocks. The grid
is 1, 2, 3, 5, 7, 10, 15, 20, 30 and 50 alerts per day. Inclusive comparisons
are the original convention.

* For F, the pooled 400 highest calibration scores plus the next score suffice
  for eight days and b at most 50. The archive retains 401 per day and model.
* For S, the 50 highest scores of each 300-block part suffice for the 50
  highest scores of the historical union. Parts crossing a UTC midnight are
  split by day while keeping the same update boundary. Tied scores retain
  their multiplicities. Daily top-1,024 scores are retained as additional
  support for counting. The largest omitted value is recorded for each part.
  A threshold at or below that bound fails the replay.
* The compact input was built from a separate scoring pass and carries the
  source digests. Its checks cover the frozen grid. It cannot regenerate
  arbitrary features or provide fresh labels. Full NPZ streams, raw third-party
  datasets and fitted models are excluded from this release.

## Optional rerun from full caches

For an existing directory of daily NPZ files, set SCORES to its path. Each
date needs a block vector, flash flag and logreg, rf and lgbm score vectors.
The default analyze command checks 54 dates plus eight calibration dates.
With only the 54 dates, supply --thresholds /tmp/tv15-check/thresholds.json
after the compact check.

```sh
SCORES=data/derived/k4_full/scores
python scripts/tv15_new_windows.py analyze --scores "$SCORES" --run /tmp/tv15-full
python scripts/tv15_new_windows.py traffic --run /tmp/tv15-full
python scripts/tv16_round6_posthoc.py tables --run /tmp/tv16
python scripts/tv16_round6_posthoc.py ties --scores "$SCORES" --run /tmp/tv16
python scripts/tv17_score_sensitivity.py --run /tmp/tv17
```

Omit --scores from TV16 ties for the offline variant. With --scores, TV16
additionally compares all 126 model-day sequential results at b = 10 against
the full arrays, including counts equal to the cutoff and equal to one.

## Optional raw reconstruction

Use the full project environment and source setup described in README.md and
docs/DATA.md. This path requires CPU torch, LightGBM, access to the Ethereum
public data and a separate DeFiHackLabs checkout at the original commit.
It can require substantial network traffic, disk space and time.
The 2024 caches are prepared by the TV12 setup as needed.

```sh
python scripts/tv15_new_windows.py extract
```

For two partitions, run both --part 0/2 and --part 1/2 before analyze.
Use a single extraction on an empty cache to avoid concurrent setup writes.
Check the two incident snapshots separately. The original checkout at
data/raw/DeFiHackLabs must be 23c7bd83ccb4524972a9493617fcc8764ab6269b.
The updated checkout at data/raw/DeFiHackLabs_tv15 must be
f29abfbd14ca5203c9c58a42d3730e3b9673e00d (18 December 2026).
The screen uses the existing historical metadata parser only.

```sh
python scripts/tv15_new_windows.py incidents --dhl data/raw/DeFiHackLabs_tv15 --run /tmp/tv15-full
```

The updated screen retains just the first week. All six weeks remain in the
workload comparison. See [the dated protocol](PROTOCOLS_TV.md) and
[the findings](FINDINGS_TEMPORAL_VALIDITY.md) for the pilot, sensitivity analyses
and limits of inference. The v0.9.0 release audit reused the full caches and
did not repeat the raw Ethereum download.
