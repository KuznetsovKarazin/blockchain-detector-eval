"""Round 5 figure: (a) load gap of budget pairs matched on 2025, in 2025 and 2026;
(b) daily review capacity that clears each X8b window at b = 10, fixed vs sequential.

Usage: python scripts/tv14_figure.py --run results/kan/tv14_20261221 --out fig_transfer.pdf
"""
from __future__ import annotations

import argparse
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd

NAMES = {"lgbm": "LightGBM", "rf": "Random forest", "logreg": "Logistic regression"}
MSTYLE = {"lgbm": ("#2a6fdb", "o"), "rf": ("#e07b00", "s"), "logreg": ("#3a9d5d", "^")}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--run", required=True)
    ap.add_argument("--out", required=True)
    a = ap.parse_args()
    run = Path(a.run)
    P = pd.read_csv(run / "transfer_pairs.csv")
    P = P[P.case == "frozen2025"]
    Q = pd.read_csv(run / "queue_by_window.csv")
    fig, (ax1, ax2) = plt.subplots(1, 2, figsize=(10, 3.8))

    for m, (col, mk) in MSTYLE.items():
        g = P[P.model == m]
        ax1.scatter(100 * g.gap_calibration.clip(lower=0.1 / 100), 100 * g.gap_test, color=col, marker=mk, s=30,
                    edgecolor="white", linewidth=0.8, label=NAMES[m], zorder=3)
    ax1.axvline(10, color="#888888", ls="--", lw=0.8)
    ax1.axhline(10, color="#888888", ls="--", lw=0.8)
    ax1.set_xscale("log")
    ax1.set_yscale("log")
    ax1.set_xlim(0.08, 200)
    ax1.set_ylim(1, 300)
    ax1.set_xlabel("load gap on the 2025 windows (%)")
    ax1.set_ylabel("load gap on the 2026 windows (%)")
    ax1.set_title("(a) pairs matched on 2025, 30 budget pairs", fontsize=10)
    ax1.text(0.1, 1.3, "within 10% in both years: none; gap 0 drawn at 0.1%", fontsize=8, color="#333333")
    ax1.legend(fontsize=8, frameon=False, loc="upper left")

    x = np.arange(3)
    for k, (pol, col, lab, dx) in enumerate([("fixed_quiet_full", "#2a6fdb", "fixed (full 2024 days)", -0.17),
                                             ("sequential_24h", "#e07b00", "sequential (previous 24 h)", 0.17)]):
        for i, m in enumerate(MSTYLE):
            v = Q[(Q.model == m) & (Q.policy == pol)].cstar.values
            jit = np.linspace(-0.08, 0.08, len(v))
            ax2.scatter(i + dx + jit, v, color=col, marker="o" if k == 0 else "s", s=18, edgecolor="white",
                        linewidth=0.6, label=lab if i == 0 else None, zorder=3)
    ax2.axhline(10, color="#888888", ls="--", lw=0.8)
    ax2.text(2.45, 10.5, "b = 10", fontsize=8, color="#333333", ha="right")
    ax2.set_yscale("log")
    ax2.set_xticks(x, [NAMES[m] for m in MSTYLE])
    ax2.set_ylabel("daily capacity clearing the window")
    ax2.set_title("(b) review capacity per window, b = 10", fontsize=10)
    ax2.set_ylim(1, 3000)
    ax2.legend(fontsize=8, frameon=False, loc="upper center", ncol=2)
    for ax in (ax1, ax2):
        ax.grid(True, which="major", color="#dddddd", lw=0.6)
        for s in ("top", "right"):
            ax.spines[s].set_visible(False)
    fig.tight_layout()
    fig.savefig(a.out)
    print("wrote", a.out)


if __name__ == "__main__":
    main()
