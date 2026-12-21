"""Round 4 figure: attacks detected vs other alarms on the 13 attack days, budgets 1..50 per day.

Usage: python scripts/tv13_figure.py --run results/kan/tv13_20261221 --out fig_matched_load.pdf
"""
from __future__ import annotations

import argparse
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
import pandas as pd
from matplotlib.ticker import NullFormatter

NAMES = {"lgbm": "LightGBM", "rf": "Random forest", "logreg": "Logistic regression"}
STYLE = {"fixed_quiet_full": ("#2a6fdb", "o", "fixed (full 2024 days)"),
         "sequential_24h": ("#e07b00", "s", "sequential (previous 24 h)")}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--run", required=True)
    ap.add_argument("--out", required=True)
    a = ap.parse_args()
    c = pd.read_csv(Path(a.run) / "curves_summary.csv")
    fig, axes = plt.subplots(1, 3, figsize=(10, 3.3), sharey=True)
    for ax, m in zip(axes, ["lgbm", "rf", "logreg"]):
        for pol, (col, mk, lab) in STYLE.items():
            g = c[(c.model == m) & (c.policy == pol)].sort_values("budget")
            ax.plot(g.other_per_attack_day, g.detected, color=col, marker=mk, ms=5, lw=2, label=lab)
            for _, r in g[g.budget.isin([1, 10, 50])].iterrows():
                ax.annotate(f"b={int(r.budget)}", (r.other_per_attack_day, r.detected), fontsize=7,
                            xytext=(3, -9 if pol == "fixed_quiet_full" else 4), textcoords="offset points",
                            color="#333333")
        ax.set_xscale("log")
        ax.xaxis.set_minor_formatter(NullFormatter())
        ax.set_title(NAMES[m], fontsize=10)
        ax.set_xlabel("other alarms per attack day")
        ax.grid(True, which="major", color="#dddddd", lw=0.6)
        ax.set_ylim(0, 13)
        for s in ("top", "right"):
            ax.spines[s].set_visible(False)
    axes[0].set_ylabel("attacks detected (of 13)")
    axes[0].legend(fontsize=8, frameon=False, loc="upper left")
    fig.tight_layout()
    fig.savefig(a.out)
    print("wrote", a.out)


if __name__ == "__main__":
    main()
