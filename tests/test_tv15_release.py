"""TV15 extraction partitions and offline replay of the frozen X11 calendar."""
import importlib.util
import json
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

ROOT = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location("tv15", ROOT / "scripts" / "tv15_new_windows.py")
tv15 = importlib.util.module_from_spec(spec)
spec.loader.exec_module(tv15)


def test_extract_all_parts():
    dates = tv15.part_dates("0/1")
    assert len(dates) == 54 and dates[0] == "2026-09-26" and dates[-1] == "2026-12-13"
    assert sorted(tv15.part_dates("0/2") + tv15.part_dates("1/2")) == dates
    for bad in ["-1/2", "2/2", "0/0", "0/55", "1", "x/y"]:
        with pytest.raises(ValueError, match="--part"):
            tv15.part_dates(bad)


def test_unit_weight_cutoff_keeps_overflow_ties():
    # A tie straddling rank 400 must be excluded in full, even at b=50.
    daily = {"rf": np.ones(100), "logreg": np.arange(100) / 100,
             "lgbm": np.repeat([0.1, 0.6, 0.8], [30, 25, 45])}
    fixed = tv15.calibration_thresholds([daily] * 8)
    for model, x in daily.items():
        scores = np.tile(x, 8)
        for b in tv15.GRID:
            expected, _ = tv15.K4.budget_threshold(scores, np.ones_like(scores), 8, b)
            assert fixed[model, b] == expected


def test_offline_analyze_and_reuse_thresholds(tmp_path, monkeypatch):
    scores = tmp_path / "scores"
    scores.mkdir()
    run = tmp_path / "run"
    run.mkdir()
    monkeypatch.setattr(tv15.T12, "TV11_RUN", tmp_path)
    monkeypatch.setattr(tv15, "R5", ROOT / tv15.R5)
    cal = [f"2024-01-{i:02}" for i in range(1, 9)]
    (tmp_path / "dates.json").write_text(json.dumps({"quiet_days": cal}))
    old = [{"part": "quiet_test", "strategy": tv15.F, "model": model,
            "budget": b, "threshold": (100 - b) / 100}
           for model in tv15.MODELS for b in tv15.T12.BUDGETS]
    pd.DataFrame(old).to_csv(tmp_path / "full_days.csv", index=False)
    x = np.arange(100)
    with pytest.raises(FileNotFoundError, match="2026-12-13"):
        tv15.cmd_analyze(run, scores)
    for i, d in enumerate(cal + tv15.part_dates("0/1")):
        np.savez(scores / f"{d}.npz", block=i * 7200 + x * 72, flash=x == 0,
                 **{m: x / 100 for m in tv15.MODELS})
    tv15.cmd_analyze(run, scores)
    for d in cal:
        (scores / f"{d}.npz").unlink()
    thr = run / "thresholds.json"
    assert tv15.thresholds(scores, thr)["rf", 50] == 0.5
    curves = pd.read_csv(run / "curves_windows.csv")
    assert len(curves) == 42 * 3 * 10 * 2
    assert (curves.alarms == curves.budget).all()
    raw = json.loads(thr.read_text())
    raw["rf"]["1"] = 1.0
    thr.write_text(json.dumps(raw))
    with pytest.raises(ValueError, match="differs from TV11"):
        tv15.thresholds(scores, thr)


def test_corrupt_receipt_and_scores(tmp_path):
    path = tmp_path / "2026-12-13.npz"
    np.savez(path, block=[1, 2], flash=[True, False], rf=[0., 1.], lgbm=[0., 1.], logreg=[np.nan, 1.])
    with pytest.raises(ValueError, match="invalid"):
        tv15.load_scores(path.stem, tmp_path)
    path.with_suffix(".json").write_text(json.dumps({"date": path.stem, "npz_sha256": "bad"}))
    with pytest.raises(ValueError, match="receipt"):
        tv15.load_scores(path.stem, tmp_path)
