"""Public TV18/TV19 replay and sensitivity checks, no private score arrays required."""
import csv
import importlib
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]


@pytest.fixture
def modules(monkeypatch):
    monkeypatch.syspath_prepend(str(ROOT / "scripts"))
    return [importlib.import_module(n) for n in (
        "tv19_compact_replay", "tv19_workload_checks", "tv19_reproduce", "verify_tv_release"
    )]


def test_fixed_cutoff_never_splits_ties(modules):
    replay = modules[0]
    assert replay.fixed_cutoff([1, 0.9, 0.9, 0.5], 2) == 1
    assert replay.fixed_cutoff([1, 1, 1, 0.2], 2) > 1
    with pytest.raises(ValueError):
        replay.fixed_cutoff([0.5], 1)


def test_past_chunks_only_and_midnight_split(modules):
    replay = modules[0]
    parts = {0: [(0.01, [(0.9, 1)])], 1: [(0.02, [(0.2, 1)]), (0.05, [(0.6, 2)])],
             2: [(0.1, [(1.0, 100)])]}
    assert replay.historical_cutoff(parts, 2, 2, 3) == 0.6
    with pytest.raises(ValueError, match="Missing history"):
        replay.historical_cutoff(parts, 2, 3, 3)
    parts[0] = [(0.6, [(0.9, 1)])]
    with pytest.raises(ValueError, match="Insufficient"):
        replay.historical_cutoff(parts, 2, 2, 3)


def test_strict_gap_rejects_tie(modules):
    work = modules[1]
    fixed = [f"F{i}" for i in range(8)] + ["F"]
    series = {f: [15] * 7 for f in fixed} | {s: [10] * 7 for s in work.HISTORIES}
    series["F0"] = [11] * 7
    series["S_3600"] = [9] * 7
    rows, _ = work.weekly_robustness({("X11", "rf", "w"): series}, fixed)
    assert rows[0]["pairs_lower"] == 26 and rows[0]["pairs_tied"] == 1
    assert rows[0]["min_gap"] == 0 and not rows[0]["all_27_lower"]


def test_capacity_is_sensitive_to_timing(modules):
    work = modules[1]
    assert work.capacity([0] * 7) == 0
    assert work.capacity([70] + [0] * 6) == 10
    assert work.capacity([0] * 6 + [70]) == 70


def test_source_and_score_inventory(modules):
    reproduce = modules[2]
    reproduce.check_tv18()
    days = reproduce.inventory()
    assert len({r[0] for r in days}) == 227
    assert sum(r[2] for r in days) == 13
    assert sum(bool(r[3]) for r in days) == 62


def test_rebuild_tv19(modules):
    modules[3].verify_sensitivity()
    folder = ROOT / "results/tv19_20261222/workload"
    with (folder / "robustness_summary.csv").open() as f:
        rows = list(csv.DictReader(f))
    for calendar, expected in (("X11", 18), ("X8b", 26)):
        assert sum(int(r["weeks_all_27_lower"]) for r in rows if r["calendar"] == calendar) == expected
