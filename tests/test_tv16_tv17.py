"""Regression tests for the post hoc workload and ranking diagnostics."""
import importlib.util
from pathlib import Path

import numpy as np
import pandas as pd
import pytest


def module(name):
    path = Path(__file__).resolve().parents[1] / "scripts" / (name + ".py")
    spec = importlib.util.spec_from_file_location(name, path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


tv16 = module("tv16_round6_posthoc")
tv17 = module("tv17_score_sensitivity")


def test_compact_replay_and_comparators(tmp_path):
    data = pd.read_csv(tv16.compact.replay(tmp_path))
    assert len(data) == 2520 and (data.delta == 0).all()
    assert data.equal_to_cutoff.between(0, data.observed).all()
    assert data.equal_at_one.between(0, data.equal_to_cutoff).all()
    report = tv16.sensitivity(data)
    assert len(report) == 120
    seq = report.loc[report.policy == tv16.S].set_index(["model", "b", "comparison"])
    assert seq.loc["logreg", 3, "ge"].total == 452
    assert seq.loc["logreg", 3, "gt"].total == 67
    assert seq.loc["rf", 10, "gt"].days_over_b == 25
    assert seq.loc["lgbm", 7, "ge"].capacity_clear_all_weeks == 15
    assert seq.loc["lgbm", 7, "ge"].worst_day == 38
    assert (seq.xs(10, level="b").weeks_lower_MAE_than_F == 6).all()


def test_no_missing_or_duplicate_days():
    df = pd.read_csv(tv16.R6 / "curves_windows.csv")
    tv16.check_grid(df, 42)
    for broken in (df.iloc[1:], pd.concat([df.iloc[1:], df.iloc[-1:]])):
        with pytest.raises(ValueError):
            tv16.check_grid(broken, 42)


def test_sequential_cutoff_uses_only_previous_blocks():
    blocks = np.arange(7501)
    scores = np.zeros(len(blocks))
    scores[100:102] = .75
    scores[7200:] = 1.
    t = tv16.seq_with_threshold(blocks, scores, 7200, 2)
    assert np.isnan(t[:7200]).all()
    assert (t[7200:7500] == .75).all() and t[7500] == 1.
    with pytest.raises(ValueError, match="history"):
        tv16.seq_with_threshold(blocks, scores, 7199, 2)


def test_recall_aggregations_and_uniform_ties():
    steps, (summary,) = tv17.elliptic()
    assert len(steps) == 25 and summary["zero_denominators"] == 10
    assert summary["ratio_of_means"] == pytest.approx(.58716192794)
    assert summary["mean_of_defined_ratios"] == pytest.approx(.64772301422)
    assert summary["pooled_ratio"] == pytest.approx(89/216)
    law = tv17.hit_distribution([.5, 1/16, 1/36])
    assert sum(law) == pytest.approx(1)
    assert law[3] == pytest.approx(1/1152)
