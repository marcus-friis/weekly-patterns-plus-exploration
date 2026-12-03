import math
from collections.abc import Collection, Sequence
from typing import Literal

import matplotlib.pyplot as plt
import numpy as np
import polars as pl
import seaborn as sns
from matplotlib.colors import LogNorm, Normalize
from matplotlib.figure import Figure
from scipy.stats import spearmanr


def plot_pairwise_density(
    df: pl.DataFrame,
    col_pairs: Sequence[tuple[str, str]],
    linear_cols: Collection[str] = (),  # everything else is log-scaled
    count_scale: Literal["log", "linear"] = "log",
    title: str | None = None,
    ncols: int = 4,
    n_bins: int = 60,
    panel_size: tuple[float, float] = (3.0, 3.0),
) -> Figure:
    """Plot a grid of 2D density histograms, one per (x, y) column pair.

    Each panel is annotated with the Spearman correlation, p-value and sample
    size. All panels share one color axis for the bin counts, scaled according
    to `count_scale`. Columns are log-scaled by default; list any that should
    be linear in `linear_cols`.
    """
    if not col_pairs:
        raise ValueError("col_pairs must contain at least one (x, y) pair")
    if count_scale not in ("log", "linear"):
        raise ValueError(f"count_scale must be 'log' or 'linear', got {count_scale!r}")

    linear = set(linear_cols)

    needed = sorted({c for pair in col_pairs for c in pair})
    missing = set(needed) - set(df.columns)
    if missing:
        raise ValueError(f"Columns not found in DataFrame: {sorted(missing)}")

    n_panels = len(col_pairs)
    ncols = min(ncols, n_panels)
    nrows = math.ceil(n_panels / ncols)

    fig, axes = plt.subplots(
        nrows,
        ncols,
        layout="constrained",
        figsize=(panel_size[0] * ncols, panel_size[1] * nrows),
        squeeze=False,
    )
    axes = axes.flatten()

    data = df.select(pl.col(needed).cast(pl.Float64))

    def scale(col: str) -> str:
        return "linear" if col in linear else "log"

    def make_bins(values: np.ndarray, col: str) -> np.ndarray:
        lo, hi = values.min(), values.max()
        if scale(col) == "log":
            return np.logspace(np.log10(lo), np.log10(hi), n_bins)
        return np.linspace(lo, hi, n_bins)

    def fmt_p(p: float) -> str:
        return "p < 0.001" if p < 1e-3 else f"p = {p:.3f}"

    # Pass 1: compute every histogram and correlation
    hists = []
    for c1, c2 in col_pairs:
        sub = data.select(c1, c2).drop_nulls()
        sub = sub.filter(pl.col(c1).is_finite() & pl.col(c2).is_finite())
        # Only log-scaled columns need strictly positive values
        for c in (c1, c2):
            if scale(c) == "log":
                sub = sub.filter(pl.col(c) > 0)

        if sub.height < 2:
            raise ValueError(f"Not enough valid rows for pair ({c1}, {c2})")

        x, y = sub[c1].to_numpy(), sub[c2].to_numpy()
        rho, p = spearmanr(x, y)
        h, xe, ye = np.histogram2d(x, y, bins=[make_bins(x, c1), make_bins(y, c2)])
        hists.append((h, xe, ye, rho, p, len(x)))

    # One shared color scale across all panels
    vmax = max(h.max() for h, *_ in hists)
    norm = (
        LogNorm(vmin=1, vmax=vmax)
        if count_scale == "log"
        else Normalize(vmin=1, vmax=vmax)
    )

    # Pass 2: draw
    mesh = None
    for ax, (c1, c2), (h, xe, ye, rho, p, n) in zip(axes, col_pairs, hists):
        h = np.where(h > 0, h, np.nan)  # hide empty cells
        mesh = ax.pcolormesh(xe, ye, h.T, norm=norm)
        ax.set(xlabel=c1, ylabel=c2, xscale=scale(c1), yscale=scale(c2))
        ax.text(
            0.04,
            0.96,
            f"ρ = {rho:.2f}\n{fmt_p(p)}\nn = {n:,}",
            transform=ax.transAxes,
            ha="left",
            va="top",
            fontsize=8,
            bbox=dict(boxstyle="round,pad=0.25", fc="white", ec="none", alpha=0.8),
        )

    # Hide any unused axes in the grid
    for ax in axes[n_panels:]:
        ax.set_visible(False)

    assert mesh, r"Mesh not defined, idk why ¯\_(ツ)_/¯"

    fig.colorbar(mesh, ax=axes[:n_panels], label="Count", shrink=0.9)
    if title:
        fig.suptitle(title)
    sns.despine(fig)
    return fig
