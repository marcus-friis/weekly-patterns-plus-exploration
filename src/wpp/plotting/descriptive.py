from collections.abc import Sequence

import contextily as cx
import matplotlib.pyplot as plt
import numpy as np
import polars as pl
import seaborn as sns
from matplotlib.figure import Figure

from wpp.config import PALETTE

from ._common import make_grid


def _require_columns(df: pl.DataFrame, columns: list[str]) -> None:
    missing = sorted(set(columns) - set(df.columns))
    if missing:
        raise ValueError(f"Missing required columns: {', '.join(missing)}")


def plot_distributions(
    df: pl.DataFrame,
    panels: Sequence[dict],
    title: str | None = None,
    ncols: int = 4,
    bins: int = 20,
    panel_size: tuple[float, float] = (3, 3),
) -> Figure:
    """One histogram panel per dict. Several `cols` are overlaid on shared bins.

    Panel keys: cols, title, xlabel, labels, log_x, log_y (all but cols optional).
    """
    fig, axes = make_grid(len(panels), ncols, panel_size)
    for ax, p in zip(axes, panels):
        cols = p["cols"]
        labels = p.get("labels", cols)
        log_x = p.get("log_x", False)

        data = []
        for c in cols:
            x = df[c].cast(pl.Float64).to_numpy()  # nulls -> NaN
            x = x[np.isfinite(x)]
            data.append(x[x > 0] if log_x else x)

        allv = np.concatenate(data)
        space = np.geomspace if log_x else np.linspace
        edges = space(allv.min(), allv.max(), bins + 1)

        for i, (d, lab) in enumerate(zip(data, labels)):
            ax.hist(d, bins=edges, alpha=0.6, color=f"C{i}", label=lab)
        ax.set(
            title=p.get("title", ""),
            xlabel=p.get("xlabel", ""),
            ylabel="Count",
            xscale="log" if log_x else "linear",
            yscale="log" if p.get("log_y", False) else "linear",
        )
        if len(cols) > 1:
            ax.legend(frameon=False)

    if title:
        fig.suptitle(title)
    sns.despine(fig)
    return fig


def plot_time_series(
    df: pl.DataFrame,
    aggs: Sequence[pl.Expr],
    panels: Sequence[tuple],
    time_col: str = "DATE_RANGE_START",
    title: str | None = None,
    ncols: int = 3,
    panel_size: tuple[float, float] = (4, 2.5),
) -> Figure:
    """Group by `time_col`, apply `aggs`, then draw one line panel per tuple.

    Panels are (cols, title) or (cols, title, labels), where cols are
    columns produced by `aggs`.
    """
    agg = df.group_by(time_col).agg(*aggs).sort(time_col)
    x = agg[time_col]

    fig, axes = make_grid(len(panels), ncols, panel_size, sharex=True)
    for ax, (cols, ttl, *rest) in zip(axes, panels):
        labels = rest[0] if rest else cols
        for i, (c, lab) in enumerate(zip(cols, labels)):
            ax.plot(x, agg[c], color=f"C{i}", label=lab)
        ax.set_title(ttl)
        ax.grid(alpha=0.15)
        if len(cols) > 1:
            ax.legend(frameon=False)

    if title:
        fig.suptitle(title)
    sns.despine(fig)
    fig.autofmt_xdate(rotation=45)
    return fig


def plot_weekly_distribution(
    pois_weekly: pl.DataFrame,
    column: str,
    *,
    ylabel: str | None = None,
    log_scale: bool = False,
) -> Figure:
    """Plot weekly median and 10/25/75/90 percentiles for a numeric column."""
    _require_columns(pois_weekly, ["DATE_RANGE_START", column])
    summary = (
        pois_weekly.group_by("DATE_RANGE_START")
        .agg(
            pl.col(column).quantile(0.10).alias("P10"),
            pl.col(column).quantile(0.25).alias("P25"),
            pl.col(column).median().alias("P50"),
            pl.col(column).quantile(0.75).alias("P75"),
            pl.col(column).quantile(0.90).alias("P90"),
        )
        .sort("DATE_RANGE_START")
    )
    x = summary["DATE_RANGE_START"].to_numpy()
    fig, ax = plt.subplots(figsize=(12, 5), constrained_layout=True)
    ax.fill_between(
        x, summary["P10"], summary["P90"], alpha=0.15, label="10th–90th percentile"
    )
    ax.fill_between(
        x, summary["P25"], summary["P75"], alpha=0.30, label="25th–75th percentile"
    )
    ax.plot(x, summary["P50"], color="black", linewidth=1.5, label="Median")
    ax.set(ylabel=ylabel or column, yscale="log" if log_scale else "linear")
    ax.grid(alpha=0.15)
    ax.legend(frameon=False)
    sns.despine(fig=fig)
    return fig


def plot_poi_metrics_ccdf(pois: pl.DataFrame) -> Figure:
    _require_columns(
        pois, ["ID_STORE", "CATEGORY", "VISITORS_FROM_CBGS", "DISTANCE_FROM_CBGS"]
    )
    fig, axes = plt.subplots(2, 2, figsize=(12, 10), constrained_layout=True)

    def draw_ccdf(ax, values: np.ndarray, **kwargs: object) -> None:
        values = np.asarray(values, dtype=float)
        values = np.sort(values[np.isfinite(values) & (values > 0)])
        if len(values) < 2:
            return
        ccdf = (len(values) - np.arange(len(values))) / len(values)
        ax.plot(values, ccdf, **kwargs)

    visitors = (
        pois.group_by("ID_STORE")
        .agg(pl.col("VISITORS_FROM_CBGS").sum())["VISITORS_FROM_CBGS"]
        .to_numpy()
    )
    draw_ccdf(axes[0, 0], visitors, marker=".", linestyle="", alpha=0.7)
    for (category,), df in (
        pois.group_by(["CATEGORY", "ID_STORE"])
        .agg(pl.col("VISITORS_FROM_CBGS").sum())
        .group_by("CATEGORY")
    ):
        draw_ccdf(
            axes[0, 1],
            df["VISITORS_FROM_CBGS"].to_numpy(),
            alpha=0.7,
            color=PALETTE.get(category, "#4C78A8"),
            label=category.replace("_", " "),
        )

    distances = (
        pois.group_by("ID_STORE")
        .agg(pl.col("DISTANCE_FROM_CBGS").mean())["DISTANCE_FROM_CBGS"]
        .to_numpy()
    )
    draw_ccdf(axes[1, 0], distances, marker=".", linestyle="", alpha=0.7)
    for (category,), df in (
        pois.group_by(["CATEGORY", "ID_STORE"])
        .agg(pl.col("DISTANCE_FROM_CBGS").mean())
        .group_by("CATEGORY")
    ):
        draw_ccdf(
            axes[1, 1],
            df["DISTANCE_FROM_CBGS"].to_numpy(),
            alpha=0.7,
            color=PALETTE.get(category, "#4C78A8"),
            label=category.replace("_", " "),
        )

    titles = [
        "Visitor counts (all POIs)",
        "Visitor counts (by category)",
        "Average distance (all POIs)",
        "Average distance (by category)",
    ]
    for ax, title in zip(axes.flat, titles):
        ax.set(title=title, xscale="log", yscale="log", ylabel="P(X ≥ x)")
    axes[0, 0].set_xlabel("Visitors")
    axes[0, 1].set_xlabel("Visitors")
    axes[1, 0].set_xlabel("Average distance (m)")
    axes[1, 1].set_xlabel("Average distance (m)")
    axes[0, 1].legend(fontsize=8)
    axes[1, 1].legend(fontsize=8)
    sns.despine(fig=fig)
    return fig


def plot_poi_map(pois: pl.DataFrame, *, zoom: str | int = "auto") -> Figure:
    fig, ax = plt.subplots()
    ax.scatter(pois["LONGITUDE"], pois["LATITUDE"], s=1, alpha=0.25, color="C0")
    cx.add_basemap(ax, crs="EPSG:4269", zoom=zoom)  # pyright: ignore[reportArgumentType]
    ax.set_axis_off()
    return fig


def plot_poi_hexbin(pois: pl.DataFrame, *, zoom: str | int = "auto") -> Figure:
    fig, ax = plt.subplots()
    ax.hexbin(
        pois["LONGITUDE"], pois["LATITUDE"], mincnt=5, bins="log", gridsize=(50, 30)
    )
    cx.add_basemap(ax, crs="EPSG:4269", zoom=zoom)  # pyright: ignore[reportArgumentType]
    ax.set_axis_off()
    return fig
