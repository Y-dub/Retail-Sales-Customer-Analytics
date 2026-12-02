"""Charts for the README."""

from __future__ import annotations

from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd
from matplotlib.colors import LinearSegmentedColormap

BLUE, ORANGE = "#257de0", "#f47230"
INK, MUTED, GRID = "#191919", "#666666", "#e6e6e6"
TITLES = {"normal_quarter": "Normal quarter (Jun – Aug 2011)", "peak_season": "Peak season (Sep – 9 Dec 2011)"}


def _style(ax):
    for s in ["top", "right"]:
        ax.spines[s].set_visible(False)
    for s in ["left", "bottom"]:
        ax.spines[s].set_color(MUTED)
    ax.tick_params(colors=MUTED, labelsize=9)
    ax.grid(axis="y", color=GRID, linewidth=0.8)
    ax.set_axisbelow(True)


def decile_chart(dec: pd.DataFrame, path: Path) -> None:
    splits = list(TITLES)
    fig, axes = plt.subplots(1, 2, figsize=(9, 3.8), dpi=150, sharey=True)
    for ax, split in zip(axes, splits):
        _style(ax)
        d = dec[dec["split_name"] == split]
        x = np.arange(len(d))
        ax.bar(x - 0.2, d["predicted"], width=0.38, color=BLUE, label="Predicted (BG/NBD)")
        ax.bar(x + 0.2, d["actual"], width=0.38, color=ORANGE, label="Actual")
        ax.set_xticks(x)
        ax.set_xticklabels(d["decile"].astype(int))
        ax.set_xlabel("Customer decile by predicted purchases", color=INK, fontsize=9)
        ax.set_title(TITLES[split], loc="left", color=INK, fontsize=10)
    axes[0].set_ylabel("Purchase days per customer\nin the holdout", color=INK, fontsize=9)
    axes[0].legend(frameon=False, fontsize=8.5, labelcolor=INK, loc="upper left")
    fig.suptitle("The ranking holds in both periods; the level falls short in the Christmas run-up",
                 x=0.01, ha="left", color=INK, fontsize=11, fontweight="bold")
    fig.tight_layout(rect=(0, 0.03, 1, 1))
    fig.savefig(path)
    plt.close(fig)


def cohort_heatmap(cohorts: pd.DataFrame, path: Path) -> None:
    c = cohorts[cohorts["months_since_first"] > 0].copy()
    # December 2011 has only 9 days of data: its cells would look like a retention collapse.
    activity = pd.to_datetime(c["cohort_month"]) + pd.to_timedelta(0, "D")
    activity = activity.dt.to_period("M") + c["months_since_first"]
    c = c[activity < pd.Period("2011-12", "M")]
    c["cohort"] = pd.to_datetime(c["cohort_month"]).dt.strftime("%b %Y")
    order = pd.to_datetime(c["cohort_month"]).sort_values().dt.strftime("%b %Y").unique()
    grid = c.pivot(index="cohort", columns="months_since_first", values="retention_pct").reindex(order)
    sizes = cohorts.groupby(pd.to_datetime(cohorts["cohort_month"]).dt.strftime("%b %Y"))["cohort_customers"].first()

    cmap = LinearSegmentedColormap.from_list("blue", ["#eef5fd", "#257de0", "#0b3d7a"])
    fig, ax = plt.subplots(figsize=(9, 5), dpi=150)
    im = ax.imshow(grid.to_numpy(), cmap=cmap, vmin=0, vmax=45, aspect="auto")
    for i in range(grid.shape[0]):
        for j in range(grid.shape[1]):
            v = grid.iat[i, j]
            if pd.notna(v):
                ax.text(j, i, f"{v:.0f}", ha="center", va="center", fontsize=7.5,
                        color="white" if v > 28 else INK)
    ax.set_xticks(range(grid.shape[1]))
    ax.set_xticklabels(grid.columns, fontsize=8, color=MUTED)
    ax.set_yticks(range(grid.shape[0]))
    labels = [f"{c}  (n={sizes[c]:,})" + ("*" if c == "Dec 2010" else "") for c in grid.index]
    ax.set_yticklabels(labels, fontsize=8, color=MUTED)
    ax.set_xlabel("Months since first purchase", color=INK, fontsize=9)
    for s in ax.spines.values():
        s.set_visible(False)
    cb = fig.colorbar(im, ax=ax, fraction=0.03, pad=0.02)
    cb.set_label("% of cohort buying in that month", color=INK, fontsize=8)
    cb.ax.tick_params(labelsize=7, colors=MUTED)
    ax.set_title("Monthly retention stays flat at 20-30%: no visible churn within the year",
                 loc="left", color=INK, fontsize=11, fontweight="bold")
    fig.text(0.01, 0.01, "*The data starts in December 2010, so that cohort includes existing customers. "
             "December 2011 (9 days of data) is left out.", color=MUTED, fontsize=7.5)
    fig.tight_layout(rect=(0, 0.03, 1, 1))
    fig.savefig(path)
    plt.close(fig)
