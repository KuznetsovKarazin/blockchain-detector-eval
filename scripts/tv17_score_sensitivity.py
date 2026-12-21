"""TV17. Post hoc checks of score ties, attack identities and recall aggregation.

    python scripts/tv17_score_sensitivity.py --run results/kan/tv17_20261222

The only refit is logistic regression on the committed K4 sample (TV4 t2025,
seed 0). The top-k experiment uses the weighted sample, the F/S overlap uses
the 13 full attack days from TV12, and Elliptic uses published TV2 step results.
No raw data download, model file, or per-day score cache is required.
"""
from __future__ import annotations

import argparse
import csv
import io
import math
import os
import sys
from pathlib import Path
from statistics import mean

import numpy as np
import pandas as pd
from threadpoolctl import threadpool_limits

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
import tv4_k4_temporal as TV4  # noqa: E402
from bal.utils.repro import atomic_write_text, set_seed, sha256_file, write_manifest  # noqa: E402

K4 = TV4.K4
FEATURES = TV4.K4_RUN / "features.parquet"
ROLLING = Path("results/transactions/tv2_20261030_x2/rolling_long.csv")
X4 = Path("results/kan/tv4_20261031_005129")
X8 = Path("results/kan/tv12_20261220")
INPUTS = (FEATURES, ROLLING, X4 / "ranking.csv", X4 / "thresholds.csv",
          X8 / "attack_score_check.csv", X8 / "attack_detection.csv")


def read(path):
    with path.open(encoding="utf-8", newline="") as stream:
        return list(csv.DictReader(stream))


def write(path, rows):
    buf = io.StringIO()
    writer = csv.DictWriter(buf, fieldnames=list(rows[0]), lineterminator="\n")
    writer.writeheader()
    writer.writerows(rows)
    atomic_write_text(path, buf.getvalue())


def attack_overlap(targets):
    """Match policies on transaction identity. Each of the 13 dates has one target."""
    data = read(X8 / "attack_detection.csv")
    rows = []
    for model in ("lgbm", "rf", "logreg"):
        sample = [r for r in data if r["model"] == model and r["budget"] == "10"]
        assert len(sample) == 13 and {r["date"]: r["hash"] for r in sample} == targets
        assert all(r["history_verified"] == "True" for r in sample)
        assert all(r[k] in ("True", "False") for r in sample for k in ("fixed_quiet_full", "sequential_24h"))
        f = {r["date"] for r in sample if r["fixed_quiet_full"] == "True"}
        s = {r["date"] for r in sample if r["sequential_24h"] == "True"}
        rows.append(dict(model=model, f=len(f), s=len(s), shared=len(f & s),
                         only_F=" ".join(sorted(f - s)), only_S=" ".join(sorted(s - f))))
    return rows


def integer_count(x):
    """Recover counts only if the stored proportions identify whole numbers."""
    assert math.isclose(x, round(x), rel_tol=0, abs_tol=1e-8), x
    return round(x)


def elliptic():
    rows = [r for r in read(ROLLING) if r["window"] == "all" and r["model"] == "logreg" and r["seed"] == "0"]
    steps = []
    for i in range(25, 50):
        sub = [r for r in rows if int(r["step"]) == i]
        ap, = [r for r in sub if r["kind"] == "ap"]
        n = integer_count(float(ap["n_labelled"]) * float(ap["base_rate"]))
        assert n > 0
        alarms = [r for r in sub if r["kind"] == "alarm" and float(r["budget"]) == 0.01]
        rec = {r["strategy"]: float(r["recall"]) for r in alarms}
        assert len(rec) == len(alarms)
        steps.append(dict(step=i, n_positive=n, recall_top=rec["topk"], recall_fixed=rec["fixed"],
                          found_top=integer_count(rec["topk"] * n), found_fixed=integer_count(rec["fixed"] * n)))
    x = [r["recall_top"] for r in steps]
    y = [r["recall_fixed"] for r in steps]
    nt, nf = sum(r["found_top"] for r in steps), sum(r["found_fixed"] for r in steps)
    assert (nt, nf, y.count(0)) == (89, 216, 10)
    summary = dict(steps=len(x), zero_denominators=y.count(0), top_mean=mean(x), fixed_mean=mean(y),
                   ratio_of_means=mean(x) / mean(y), mean_of_defined_ratios=mean(a / b for a, b in zip(x, y) if b),
                   top_hits=nt, fixed_hits=nf, pooled_ratio=nt / nf)
    return steps, [summary]


def hit_distribution(probabilities):
    """Exact convolution for independent uniform permutations within tied groups."""
    mass = [1.0]
    for p in probabilities:
        assert 0 <= p <= 1
        mass = [(1 - p) * a + p * b for a, b in zip(mass + [0.0], [0.0] + mass)]
    assert math.isclose(sum(mass), 1.0)
    return mass


def topk_cases(test, k, threshold, reference):
    stable = TV4.topk_alarms(test, test.p.to_numpy(), k)
    raw = TV4.topk_alarms(test, test.z.to_numpy(), k)
    rows = []
    for day, group in test.assign(stable=stable, raw=raw).groupby("day"):
        assert group.y.sum() == 1
        attack = group.loc[group.y == 1].iloc[0]
        ref = reference[day]
        published = float(ref["score_sample_run"])
        assert attack["hash"] == ref["hash"]
        assert attack.p == published == float(ref["score_full_day"]), (
            day, attack.p, published, "Check the pinned numerical stack and CPU")
        above = sum(group.loc[group.p > attack.p, "weight"])
        tied = group[group.p == attack.p]
        # The random-order law needs unit weights in the tied group and an
        # integer number of unfilled slots when the quota cuts through it.
        assert (tied.weight == 1).all()
        slots = integer_count(min(len(tied), max(0, k - above)))
        low, high = float(slots == len(tied)), float(slots > 0)
        assert low <= attack.stable <= high
        rows.append(dict(k=k, day=day, score=attack.p, score_published=published, score_exact=1,
                         weight_above=above, tie_size=len(tied), logit=float(attack.z),
                         logit_weight_above=sum(group.loc[group.z > attack.z, "weight"]),
                         logit_tie_size=sum(group.z == attack.z), fixed_I=int(attack.p >= threshold),
                         top_stable=attack.stable, top_logit=attack.raw, top_low=low, top_high=high,
                         top_expected_random=slots / len(tied)))
    assert len(rows) == 13
    return rows


def k4():
    assert sha256_file(FEATURES) == "7db6a6728b02f51d62bbd0c282254eb5f2bf4e99fca7c87be806cb4021b22671"
    df = pd.read_parquet(FEATURES)
    x = K4.transform(df)
    y, w, year = df.y.to_numpy(), df.weight.to_numpy(), df.day.str[:4].to_numpy()
    end, validation, years = TV4.SPLITS["t2025"]
    tr, va, te = year <= end, year == validation, np.isin(year, years)
    assert tuple(int(mask.sum()) for mask in (tr, va, te)) == (125965, 70414, 141492)
    assert tuple(int(y[mask].sum()) for mask in (tr, va, te)) == (18, 9, 13)
    set_seed(0)
    model = K4.logreg(seed=0).fit(x[tr], y[tr])
    p = np.asarray(model.predict_score(x), dtype=float)
    # Keep the original float32 predictor and compare rankings only. Threshold I
    # continues to operate on the original probabilities for both comparisons.
    z = model.est.decision_function(model.sc.transform(K4.transform(df[te])))
    test = df[te].assign(p=p[te], z=z)
    targets = dict(zip(test.day[test.y == 1], test["hash"][test.y == 1]))
    assert len(targets) == len(set(targets.values())) == 13
    ref = [r for r in read(X8 / "attack_score_check.csv") if r["model"] == "logreg"]
    assert len(ref) == 13 and {r["date"]: r["hash"] for r in ref} == targets
    by_day = {r["date"]: r for r in ref}

    def published(file):
        return [r for r in read(X4 / file) if r["split"] == "t2025" and r["window"] == "all"
                and r["model"] == "logreg" and r["seed"] == "0"]

    ranking, = published("ranking.csv")
    ap = []
    for name, scores in (("probability", p[te]), ("logit", z)):
        plain, weighted = K4.ap(y[te], scores), K4.ap(y[te], scores, w[te])
        if name == "probability":
            assert math.isclose(plain, float(ranking["test_ap"]))
            assert math.isclose(weighted, float(ranking["test_ap_weighted"]))
        ap.append(dict(score=name, sample_AP=plain, weighted_AP=weighted))

    cases, summary, law = [], [], []
    thresholds = published("thresholds.csv")
    neg = va & (y == 0)
    for k in (1, 10):
        threshold, _ = K4.budget_threshold(p[neg], w[neg], df.day[va].nunique(), k)
        orig = {r["strategy"]: r for r in thresholds if int(r["budget"]) == k}
        assert threshold == float(orig["fixed_incident"]["threshold"]), "Check the pinned numerical stack"
        rows = topk_cases(test, k, threshold, by_day)
        cases.extend(rows)
        fixed = sum(r["fixed_I"] for r in rows)
        assert math.isclose(fixed / len(rows), float(orig["fixed_incident"]["recall"]))
        for key in ("top_stable", "top_logit", "top_low", "top_high", "top_expected_random"):
            hits = sum(r[key] for r in rows)
            if key == "top_stable":
                assert math.isclose(hits / len(rows), float(orig["topk"]["recall"]))
            summary.append(dict(k=k, method=key, hits=hits, fixed_hits=fixed, recall=hits / len(rows),
                                ratio_to_original_fixed=hits / fixed))
        mass = hit_distribution(r["top_expected_random"] for r in rows)
        law.extend(dict(k=k, hits=h, p=prob, meets_cell_criterion=int(2 * h >= fixed))
                   for h, prob in enumerate(mass) if prob)
    assert math.isclose(sum(r["p"] for r in law if r["k"] == 1 and r["meets_cell_criterion"]), 1 / 1152)
    return {"K4_LR_by_attack.csv": cases, "K4_LR_summary.csv": summary, "K4_LR_uniform_ties.csv": law,
            "K4_LR_AP.csv": ap, "K4_attack_days_overlap.csv": attack_overlap(targets)}


def main():
    if not __debug__:
        raise RuntimeError("Run without -O so all replication checks are active.")
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--run", type=Path, default=Path("results/kan/tv17_20261222"))
    run = parser.parse_args().run.resolve()
    os.chdir(ROOT)
    tables = {}
    tables["Elliptic_LR_1pct_steps.csv"], tables["Elliptic_LR_1pct_summary.csv"] = elliptic()
    with threadpool_limits(limits=1):
        tables.update(k4())
    run.mkdir(parents=True, exist_ok=True)
    for name, rows in tables.items():
        write(run / name, rows)
    write_manifest(run, script=Path(__file__).name, data_files=INPUTS,
                   config=dict(status="post hoc", split="t2025", model="logreg", seed=0, window="all",
                               budgets=[1, 10], elliptic_budget=0.01, threads=1, full_day_overlap_budget=10),
                   extra={"output_sha256": {name: sha256_file(run / name) for name in sorted(tables)}})
    print("TV17 checks passed: 13 K4 targets, 2 thresholds, 25 Elliptic steps, 7 result tables.")


if __name__ == "__main__":
    main()
