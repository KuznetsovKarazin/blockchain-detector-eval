"""Reproduce the v0.9.1 reference tables without AWS or a Git checkout.

Run from the repository root with requirements-tv.txt. A nonzero exit means
that a required input, archived result, or rerun failed validation.
"""
import csv
import hashlib
import json
import math
import os
from pathlib import Path
import subprocess
import sys
import tempfile

ROOT = Path(__file__).resolve().parents[1]
KAN = ROOT / "results/kan"
TV15, TV16, TV17 = [KAN / f"tv{i}_20261222" for i in (15, 16, 17)]


def check(ok, msg):
    if not ok:
        raise ValueError(msg)


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def compare(a, b):
    """Match both shape and order. Only numeric round-off is tolerated."""
    def rows(p):
        with p.open(encoding="utf-8", newline="") as stream:
            return list(csv.reader(stream))
    actual, expected = rows(a), rows(b)
    check(len(actual) == len(expected) and len(actual) > 1, f"row count: {a}")
    for i, (x, y) in enumerate(zip(actual, expected), start=1):
        check(len(x) == len(y), f"column count: {a} row {i}")
        for p, q in zip(x, y):
            if p != q:
                check(math.isclose(float(p), float(q), rel_tol=1e-12, abs_tol=1e-14),
                      f"{a} row {i}: {p} vs {q}")


def verify_sensitivity():
    """Run TV19 from scratch, comparing every row and the provenance of the inputs."""
    stored = ROOT / "results/tv19_20261222"
    ref = json.loads((stored / "manifest.json").read_text())
    for section in ("code_sha256", "data"):
        for name, digest in ref[section].items():
            check(sha(ROOT / name) == digest, f"TV19 {section}: {name}")
    expected = ref["output_sha256"]
    check(len(expected) == 15 and set(expected) == {
        p.relative_to(stored).as_posix() for p in stored.rglob("*.csv")
    }, "TV19 table inventory")
    for name, digest in expected.items():
        check(sha(stored / name) == digest, f"TV19 archived table: {name}")
    with tempfile.TemporaryDirectory() as temp:
        dest = Path(temp)
        subprocess.run([sys.executable, "-B", "scripts/tv19_reproduce.py", "--output", temp],
                       check=True, cwd=ROOT)
        new = json.loads((dest / "manifest.json").read_text())
        actual = new.pop("output_sha256")
        ref.pop("output_sha256")
        check(ref == new and set(expected) == set(actual), "TV19 input or run metadata")
        for name in sorted(expected):
            if actual[name] != expected[name]:
                check(name.startswith("monitors/"), f"TV19 byte mismatch: {name}")
                compare(dest / name, stored / name)
                print(f"Numeric comparison within tolerance (different bytes): {name}")
        identical = sum(actual[n] == expected[n] for n in expected)
    print(f"Passed TV19: {identical}/15 byte-identical CSVs, all values checked. "
          "27 cutoffs, 1,512 TV18 X11 counts, 60 model-weeks, 78 priority rows, PSI and EM.")


def run():
    check(__debug__, "Run without -O so that all validation checks are active")
    os.chdir(ROOT)
    for line in (ROOT / "results/TV_0.9.1_SHA256SUMS.txt").read_text().splitlines():
        digest, name = line.split("  ", 1)
        check(sha(ROOT / name) == digest, f"v0.9.1 checksum: {name}")
    for line in (KAN / "TV_0.9.0_SHA256SUMS.txt").read_text().splitlines():
        digest, name = line.split("  ", 1)
        check(sha(ROOT / name) == digest, f"release checksum: {name}")
    for path in (TV15, TV16, TV17):
        for p in path.glob("manifest*.json"):
            meta = json.loads(p.read_text())
            check(not meta.get("data_missing"), f"missing input at run time: {p}")
            if "git_commit" in meta:
                check(meta["git_dirty"] is False and meta["git_commit"], f"code state: {p}")
            for name, digest in meta["data"].items():
                if name.startswith("data/"):
                    continue  # Raw-score caches are optional for the compact replay.
                check(sha(ROOT / name) == digest, f"input: {name}")
            for name, digest in meta.get("output_sha256", {}).items():
                check(sha(path / name) == digest, f"output: {name}")
    for folder, count in ((TV15, 12), (TV16, 6)):
        prev = folder.with_name(folder.name.replace("20261222", "20261221"))
        csvs = list(prev.glob("*.csv"))
        check(len(csvs) == count, str(prev))
        for p in csvs:
            check(p.read_bytes() == (folder / p.name).read_bytes(), f"historical output: {p}")
    print("Release hashes, provenance and 18 original TV15/16 tables verified.", flush=True)
    with tempfile.TemporaryDirectory() as temp:
        dest = Path(temp)
        for args in (["tv16_round6_posthoc.py", "tables"], ["tv16_round6_posthoc.py", "ties"],
                     ["tv17_score_sensitivity.py"]):
            subprocess.run([sys.executable, "-B", "scripts/" + args[0], *args[1:], "--run", str(dest)],
                           check=True, stdout=subprocess.DEVNULL)
        tables = [p for d in (TV16, TV17) for p in d.glob("*.csv")]
        check(len(tables) == 15, "expected 15 replay tables")
        for p in tables:
            compare(dest / p.name, p)
        check(json.loads((dest / "thresholds.json").read_text()) ==
              json.loads((TV15 / "thresholds.json").read_text()), "30 calibration cutoffs")
    print("Passed: 2,520 X11 counts, 30 cutoffs, 15 TV16/17 CSVs, 13 K4 targets and 25 Elliptic steps.", flush=True)
    verify_sensitivity()


if __name__ == "__main__":
    run()
