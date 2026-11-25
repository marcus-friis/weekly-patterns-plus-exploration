from pathlib import Path

import contextily as cx
import matplotlib.pyplot as plt
import numpy as np
import polars as pl
import seaborn as sns
from matplotlib.figure import Figure

from wpp.config import PALETTE
from wpp.utils import project_root


def _require_columns(df: pl.DataFrame, columns: list[str]) -> None:
    missing = sorted(set(columns) - set(df.columns))
    if missing:
        raise ValueError(f"Missing required columns: {', '.join(missing)}")


def _save_figure(fig: Figure, path: Path, *, dpi: int = 200) -> None:
    fig.savefig(path, dpi=dpi, bbox_inches="tight")
    plt.close(fig)


def plot_pois_weekly(pois_weekly: pl.DataFrame) -> Figure:
    """Plot row count, unique POIs, total visitors, and median visitors by week."""
    _require_columns(
        pois_weekly,
        [
            "DATE_RANGE_START",
            "ID_STORE",
            "VISITS_FROM_CBGS",
            "DISTANCE_FROM_CBGS",
            "SEGREGATION",
        ],
    )
    agg = (
        pois_weekly.group_by("DATE_RANGE_START")
        .agg(
            pl.len().alias("NUM_ROWS"),
            pl.col("ID_STORE").n_unique().alias("NUM_POIS"),
            pl.col("VISITS_FROM_CBGS").sum().alias("VISITS_FROM_CBGS"),
            pl.col("VISITS_FROM_CBGS").median().alias("MEDIAN_VISITS_FROM_CBGS"),
            pl.col("DISTANCE_FROM_CBGS").mean().alias("MEAN_DIST"),
            pl.col("SEGREGATION").mean().alias("MEAN_SEGREGATION"),
        )
        .sort("DATE_RANGE_START")
    )

    fig, axes = plt.subplots(
        3,
        2,
        figsize=(12, 10),
        sharex=True,
        constrained_layout=True,
    )

    plots = [
        ("NUM_ROWS", "Rows"),
        ("NUM_POIS", "Unique POIs"),
        ("VISITS_FROM_CBGS", "Total visitors"),
        ("MEDIAN_VISITS_FROM_CBGS", "Median visitors per row"),
        ("MEAN_DIST", "Mean distance"),
        ("MEAN_SEGREGATION", "Mean segregation"),
    ]

    for ax, (column, title) in zip(axes.flat, plots):
        ax.plot(
            agg["DATE_RANGE_START"],
            agg[column],
        )
        ax.set_title(title)
        ax.grid(alpha=0.15)

    axes[2, 0].set_ylabel("Distance")
    axes[2, 1].set_ylabel("Segregation")

    sns.despine(fig=fig)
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
        pois, ["ID_STORE", "CATEGORY", "VISITS_FROM_CBGS", "DISTANCE_FROM_CBGS"]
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
        .agg(pl.col("VISITS_FROM_CBGS").sum())["VISITS_FROM_CBGS"]
        .to_numpy()
    )
    draw_ccdf(axes[0, 0], visitors, marker=".", linestyle="", alpha=0.7)
    for (category,), df in (
        pois.group_by(["CATEGORY", "ID_STORE"])
        .agg(pl.col("VISITS_FROM_CBGS").sum())
        .group_by("CATEGORY")
    ):
        draw_ccdf(
            axes[0, 1],
            df["VISITS_FROM_CBGS"].to_numpy(),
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


def plot_all(
    *,
    pois: pl.DataFrame | None = None,
    pois_weekly: pl.DataFrame | None = None,
    base_path: Path | None = None,
) -> None:
    base_path = base_path or project_root() / "figures" / "descriptive"
    base_path.mkdir(parents=True, exist_ok=True)

    if pois is not None:
        _save_figure(plot_poi_metrics_ccdf(pois), base_path / "poi_metrics_ccdf.png")

        for (msa,), g in pois.group_by("CBSA_NAME"):
            _save_figure(plot_poi_map(g, zoom=4), base_path / f"{msa}_map.png")
            _save_figure(plot_poi_hexbin(g, zoom=4), base_path / f"{msa}_hexbin.png")

    if pois_weekly is not None:
        _save_figure(plot_pois_weekly(pois_weekly), base_path / "pois_weekly_stats.pdf")
        _save_figure(
            plot_weekly_distribution(
                pois_weekly,
                "DISTANCE_FROM_CBGS",
                ylabel="Average distance",
                log_scale=True,
            ),
            base_path / "weekly_distance_distribution.pdf",
        )
        _save_figure(
            plot_weekly_distribution(
                pois_weekly,
                "NUM_HOME_GROUPS",
                ylabel="Number of home groups",
                log_scale=True,
            ),
            base_path / "weekly_home_group_distribution.pdf",
        )
