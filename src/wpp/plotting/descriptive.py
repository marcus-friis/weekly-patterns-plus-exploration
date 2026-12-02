from pathlib import Path

import contextily as cx
import matplotlib.pyplot as plt
import numpy as np
import polars as pl
import seaborn as sns
from matplotlib.colors import LogNorm
from matplotlib.figure import Figure
from scipy.stats import spearmanr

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
            "VISITORS_FROM_CBGS",
            "DISTANCE_FROM_CBGS",
            "SEGREGATION",
        ],
    )
    agg = (
        pois_weekly.group_by("DATE_RANGE_START")
        .agg(
            pl.len().alias("NUM_ROWS"),
            pl.col("ID_STORE").n_unique().alias("NUM_POIS"),
            pl.col("VISITORS_FROM_CBGS").sum().alias("VISITORS_FROM_CBGS"),
            pl.col("VISITORS_FROM_CBGS").median().alias("MEDIAN_VISITS_FROM_CBGS"),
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
        ("VISITORS_FROM_CBGS", "Total visitors"),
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


def plot_poi_week_distributions(pois_weekly: pl.DataFrame) -> Figure:
    def overlay_hist(ax, df, cols, labels, log_x=False, log_y=False, bins=20):
        data = []
        for c in cols:
            x = df[c].cast(pl.Float64).to_numpy()  # nulls -> NaN
            data.append(x[np.isfinite(x)])
        allv = np.concatenate(data)
        if log_x:
            allv = allv[allv > 0]
            edges = np.geomspace(allv.min(), allv.max(), bins + 1)
            ax.set_xscale("log")
        else:
            edges = np.linspace(allv.min(), allv.max(), bins + 1)
        for i, (d, lab) in enumerate(zip(data, labels)):
            ax.hist(d, bins=edges, alpha=0.6, color=f"C{i}", label=lab)
        if log_y:
            ax.set_yscale("log")
        if len(cols) > 1:
            ax.legend(frameon=False)

    fig, axes = plt.subplots(2, 4, figsize=(12, 6))
    overlay_hist(
        axes[0, 0],
        pois_weekly,
        ["VISITOR_COUNTS", "VISITORS_FROM_CBGS"],
        ["SafeGraph", "Visits"],
        log_x=True,
        log_y=True,
    )
    axes[0, 0].set_title("Visitors")
    axes[0, 0].set_xlabel("Visitors per week")

    overlay_hist(
        axes[0, 1],
        pois_weekly,
        ["DISTANCE_FROM_HOME", "DISTANCE_FROM_CBGS"],
        ["SafeGraph", "Visits"],
        log_x=True,
        log_y=True,
    )
    axes[0, 1].set_title("Distance from home")
    axes[0, 1].set_xlabel("Distance (m)")

    overlay_hist(
        axes[1, 0], pois_weekly, ["MEDIAN_DWELL"], ["Dwell"], log_x=True, log_y=True
    )
    axes[1, 0].set_title("Median dwell time")
    axes[1, 0].set_xlabel("Minutes")

    overlay_hist(axes[1, 1], pois_weekly, ["SEGREGATION"], ["Segregation"])
    axes[1, 1].set_title("Segregation")
    axes[1, 1].set_xlabel("Index")

    overlay_hist(
        axes[0, 2],
        pois_weekly,
        ["AVG_TMEAN", "AVG_TMIN", "AVG_TMAX"],
        ["TMEAN", "TMIN", "TMAX"],
    )
    axes[0, 2].set_title("Weekly average temperature")
    axes[0, 2].set_xlabel("°C")

    overlay_hist(
        axes[1, 2],
        pois_weekly,
        ["AVG_TMEAN_ANOM", "AVG_TMIN_ANOM", "AVG_TMAX_ANOM"],
        ["TMEAN", "TMIN", "TMAX"],
    )
    axes[1, 2].set_title("Weekly average temperature anomaly")
    axes[1, 2].set_xlabel("°C")

    overlay_hist(
        axes[0, 3],
        pois_weekly.with_columns(pl.col("NUM_HOME_GROUPS").fill_null(0)),
        ["NUM_HOME_GROUPS"],
        ["Number of CBGS"],
        log_y=True,
    )
    axes[0, 3].set_title("Number of CBGS")
    axes[0, 3].set_xlabel("Count")

    for ax in axes.flatten():
        sns.despine(ax=ax)
    for ax in axes[:, 0]:
        ax.set_ylabel("Count")

    fig.suptitle(r"Distributions per POI $\times$ week")
    fig.tight_layout()
    return fig


def plot_poi_week_over_time(pois_weekly: pl.DataFrame) -> Figure:
    def plot_lines(ax, df, cols, labels):
        for i, (c, lab) in enumerate(zip(cols, labels)):
            ax.plot(df["DATE_RANGE_START"], df[c], color=f"C{i}", label=lab)
        if len(cols) > 1:
            ax.legend(frameon=False)
        ax.grid(alpha=0.15)

    fig, axes = plt.subplots(2, 3, figsize=(12, 5), sharex=True)
    df = (
        pois_weekly.group_by("DATE_RANGE_START")
        .agg(
            pl.col("ID_STORE").n_unique().alias("NUM_POIS"),
            pl.col("NUM_HOME_GROUPS").is_not_null().sum().alias("NUM_POIS_WITH_HOME"),
            pl.col("VISITORS_FROM_CBGS").sum().alias("VISITORS_FROM_CBGS"),
            pl.col("VISITOR_COUNTS").sum().alias("VISITOR_COUNTS"),
            pl.col("VISITORS_FROM_CBGS").median().alias("MEDIAN_VISITS_FROM_CBGS"),
            pl.col("DISTANCE_FROM_HOME").mean().alias("MEAN_DISTANCE_FROM_HOME"),
            pl.col("DISTANCE_FROM_CBGS").mean().alias("MEAN_DISTANCE_FROM_CBGS"),
            pl.col("SEGREGATION").mean().alias("MEAN_SEGREGATION"),
            (
                (pl.col("SEGREGATION") * pl.col("VISITORS_FROM_CBGS")).sum()
                / pl.col("VISITORS_FROM_CBGS").sum()
            ).alias("W_MEAN_SEGREGATION"),
            pl.col(
                [
                    "AVG_TMEAN",
                    "AVG_TMIN",
                    "AVG_TMAX",
                    "AVG_TMEAN_ANOM",
                    "AVG_TMIN_ANOM",
                    "AVG_TMAX_ANOM",
                ]
            ).mean(),
        )
        .sort("DATE_RANGE_START")
    )

    plot_lines(axes[0, 0], df, ["NUM_POIS"], ["NUM_POIS"])
    axes[0, 0].set_title("#POIs")
    plot_lines(
        axes[0, 1],
        df,
        ["VISITOR_COUNTS", "VISITORS_FROM_CBGS"],
        ["SafeGraph", "Visits"],
    )
    axes[0, 1].set_title("Mean visitors")
    plot_lines(
        axes[1, 0],
        df,
        ["MEAN_DISTANCE_FROM_HOME", "MEAN_DISTANCE_FROM_CBGS"],
        ["SafeGraph", "Visits"],
    )
    axes[1, 0].set_title("Mean distance")
    plot_lines(
        axes[1, 1],
        df,
        ["MEAN_SEGREGATION", "W_MEAN_SEGREGATION"],
        ["Unweighted", "Weighted"],
    )
    axes[1, 1].set_title("Mean segregation")

    plot_lines(
        axes[0, 2], df, ["AVG_TMEAN", "AVG_TMIN", "AVG_TMAX"], ["TMEAN", "TMIN", "TMAX"]
    )
    axes[0, 2].set_title("Mean temperature")
    plot_lines(
        axes[1, 2],
        df,
        ["AVG_TMEAN_ANOM", "AVG_TMIN_ANOM", "AVG_TMAX_ANOM"],
        ["TMEAN", "TMIN", "TMAX"],
    )
    axes[1, 2].set_title("Mean temperature anomaly")

    sns.despine(fig=fig)
    fig.suptitle(r"Aggregate POI over time")
    fig.tight_layout()

    return fig


def plot_poi_relations(pois: pl.DataFrame) -> Figure:
    fig, axes = plt.subplots(2, 4, layout="constrained", figsize=(12, 6))
    axes = axes.flatten()

    linear_cols = {"SEGREGATION", "MEDIAN_DWELL"}  # everything else is log-scaled

    df = pois.with_columns(
        pl.col(
            "VISITOR_COUNTS", "VISITORS_FROM_CBGS", "SEGREGATION", "MEDIAN_DWELL"
        ).cast(pl.Float64)
    )

    col_pairs = [
        ("VISITOR_COUNTS", "VISITORS_FROM_CBGS"),
        ("DISTANCE_FROM_HOME", "DISTANCE_FROM_CBGS"),
        ("DISTANCE_FROM_HOME", "VISITOR_COUNTS"),
        ("DISTANCE_FROM_CBGS", "VISITORS_FROM_CBGS"),
        ("VISITORS_FROM_CBGS", "SEGREGATION"),
        ("DISTANCE_FROM_CBGS", "SEGREGATION"),
        ("DISTANCE_FROM_HOME", "MEDIAN_DWELL"),
        ("SEGREGATION", "MEDIAN_DWELL"),
    ]

    def scale(col: str) -> str:
        return "linear" if col in linear_cols else "log"

    def make_bins(values: np.ndarray, col: str, n: int = 60) -> np.ndarray:
        lo, hi = values.min(), values.max()
        if scale(col) == "log":
            return np.logspace(np.log10(lo), np.log10(hi), n)
        return np.linspace(lo, hi, n)

    def fmt_p(p: float) -> str:
        if p == 0 or p < 1e-3:
            return "p < 0.001"
        return f"p = {p:.3f}"

    # Pass 1: compute every histogram and correlation
    hists = []
    for c1, c2 in col_pairs:
        sub = df.select(c1, c2).drop_nulls()
        sub = sub.filter(pl.col(c1).is_finite() & pl.col(c2).is_finite())
        # Only log-scaled columns need strictly positive values
        for c in (c1, c2):
            if scale(c) == "log":
                sub = sub.filter(pl.col(c) > 0)

        x, y = sub[c1].to_numpy(), sub[c2].to_numpy()
        rho, p = spearmanr(x, y)
        h, xe, ye = np.histogram2d(x, y, bins=[make_bins(x, c1), make_bins(y, c2)])
        hists.append((h, xe, ye, rho, p, len(x)))

    # One shared color scale across all panels
    vmax = max(h.max() for h, *_ in hists)
    norm = LogNorm(vmin=1, vmax=vmax)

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

    assert mesh, r"Mesh not defined, idk why ¯\_(ツ)_/¯"

    fig.colorbar(mesh, ax=axes, label="Count", shrink=0.9)
    fig.suptitle("Metric relationships")
    sns.despine(fig)
    return fig


def plot_cbgs_weekly(cbgs_weekly: pl.DataFrame) -> Figure:
    """Plot CBG coverage and mean outbound mobility metrics by week."""

    _require_columns(
        cbgs_weekly,
        [
            "DATE_RANGE_START",
            "GEOID",
            "VISITOR_COUNTS",
            "DISTANCE_FROM_CBG",
            "NUM_DESTINATIONS",
            "SEGREGATION",
        ],
    )

    agg = (
        cbgs_weekly.group_by("DATE_RANGE_START")
        .agg(
            pl.len().alias("NUM_ROWS"),
            pl.col("GEOID").n_unique().alias("NUM_CBGS"),
            pl.col("VISITOR_COUNTS").sum().alias("VISITOR_COUNTS"),
            pl.col("VISITOR_COUNTS").median().alias("MEDIAN_VISITOR_COUNTS"),
            pl.col("DISTANCE_FROM_CBG").mean().alias("MEAN_DISTANCE"),
            pl.col("NUM_DESTINATIONS").mean().alias("MEAN_NUM_DESTINATIONS"),
            pl.col("SEGREGATION").mean().alias("MEAN_EXPERIENCED_SEGREGATION"),
            (
                (pl.col("SEGREGATION") * pl.col("VISITOR_COUNTS")).sum()
                / pl.col("VISITOR_COUNTS").sum()
            ).alias("WEIGHTED_EXPERIENCED_SEGREGATION"),
        )
        .sort("DATE_RANGE_START")
    )

    fig, axes = plt.subplots(
        4,
        2,
        figsize=(12, 12),
        sharex=True,
        constrained_layout=True,
    )

    plots = [
        ("NUM_ROWS", "Rows"),
        ("NUM_CBGS", "Unique CBGs"),
        ("VISITOR_COUNTS", "Total outbound visitors"),
        ("MEDIAN_VISITOR_COUNTS", "Median visitors per CBG"),
        ("MEAN_DISTANCE", "Mean distance"),
        ("MEAN_NUM_DESTINATIONS", "Mean destinations"),
        (
            "MEAN_EXPERIENCED_SEGREGATION",
            "Mean experienced segregation",
        ),
        (
            "WEIGHTED_EXPERIENCED_SEGREGATION",
            "Visitor-weighted experienced segregation",
        ),
    ]

    for ax, (column, title) in zip(axes.flat, plots):
        ax.plot(
            agg["DATE_RANGE_START"],
            agg[column],
        )
        ax.set_title(title)
        ax.grid(alpha=0.15)

    axes[2, 0].set_ylabel("Distance (m)")
    axes[2, 1].set_ylabel("Destination CBGs")
    axes[3, 0].set_ylabel("Segregation")
    axes[3, 1].set_ylabel("Segregation")

    fig.suptitle("Aggregate CBG mobility over time")

    sns.despine(fig=fig)

    return fig


def plot_cbg_week_distributions(cbgs_weekly: pl.DataFrame) -> Figure:
    def overlay_hist(ax, df, cols, labels, log_x=False, log_y=False, bins=20):
        data = []
        for c in cols:
            x = df[c].cast(pl.Float64).to_numpy()  # nulls -> NaN
            data.append(x[np.isfinite(x)])
        allv = np.concatenate(data)
        if log_x:
            allv = allv[allv > 0]
            edges = np.geomspace(allv.min(), allv.max(), bins + 1)
            ax.set_xscale("log")
        else:
            edges = np.linspace(allv.min(), allv.max(), bins + 1)
        for i, (d, lab) in enumerate(zip(data, labels)):
            ax.hist(d, bins=edges, alpha=0.6, color=f"C{i}", label=lab)
        if log_y:
            ax.set_yscale("log")
        if len(cols) > 1:
            ax.legend(frameon=False)

    fig, axes = plt.subplots(2, 2, figsize=(8, 6))
    overlay_hist(
        axes[0, 0],
        cbgs_weekly,
        ["VISITOR_COUNTS"],
        ["VISITOR_COUNTS"],
        log_x=True,
        log_y=True,
    )
    axes[0, 0].set_title("Visitors")
    axes[0, 0].set_xlabel("Visitors per week")

    overlay_hist(
        axes[0, 1],
        cbgs_weekly,
        ["DISTANCE_FROM_CBG"],
        ["DISTANCE_FROM_CBG"],
        log_x=True,
        log_y=True,
    )
    axes[0, 1].set_title("Distance from home")
    axes[0, 1].set_xlabel("Distance (m)")

    overlay_hist(axes[1, 1], cbgs_weekly, ["SEGREGATION"], ["Segregation"])
    axes[1, 1].set_title("Segregation")
    axes[1, 1].set_xlabel("Index")

    # overlay_hist(
    #     axes[0, 2],
    #     pois_weekly,
    #     ["AVG_TMEAN", "AVG_TMIN", "AVG_TMAX"],
    #     ["TMEAN", "TMIN", "TMAX"],
    # )
    # axes[0, 2].set_title("Weekly average temperature")
    # axes[0, 2].set_xlabel("°C")
    #
    # overlay_hist(
    #     axes[1, 2],
    #     pois_weekly,
    #     ["AVG_TMEAN_ANOM", "AVG_TMIN_ANOM", "AVG_TMAX_ANOM"],
    #     ["TMEAN", "TMIN", "TMAX"],
    # )
    # axes[1, 2].set_title("Weekly average temperature anomaly")
    # axes[1, 2].set_xlabel("°C")

    overlay_hist(
        axes[1, 0],
        cbgs_weekly.with_columns(pl.col("NUM_DESTINATIONS").fill_null(0)),
        ["NUM_DESTINATIONS"],
        ["Number of CBGS"],
        log_y=True,
    )
    axes[1, 0].set_title("Number of CBGS")
    axes[1, 0].set_xlabel("Count")

    for ax in axes.flatten():
        sns.despine(ax=ax)
    for ax in axes[:, 0]:
        ax.set_ylabel("Count")

    fig.suptitle(r"Distributions per CBG $\times$ week")
    fig.tight_layout()
    return fig


def plot_cbg_week_over_time(cbgs_weekly: pl.DataFrame) -> Figure:
    def plot_lines(ax, df, cols, labels):
        for i, (c, lab) in enumerate(zip(cols, labels)):
            ax.plot(df["DATE_RANGE_START"], df[c], color=f"C{i}", label=lab)
        if len(cols) > 1:
            ax.legend(frameon=False)
        ax.grid(alpha=0.15)

    fig, axes = plt.subplots(2, 2, figsize=(12, 5), sharex=True)
    df = (
        cbgs_weekly.group_by("DATE_RANGE_START")
        .agg(
            pl.col("GEOID").n_unique().alias("NUM_CBGS"),
            pl.col("NUM_DESTINATIONS").is_not_null().sum().alias("NUM_DESTINATIONS"),
            pl.col("VISITOR_COUNTS").sum().alias("VISITOR_COUNTS"),
            pl.col("DISTANCE_FROM_CBG").mean().alias("MEAN_DISTANCE_FROM_CBG"),
            pl.col("SEGREGATION").mean().alias("MEAN_SEGREGATION"),
            (
                (pl.col("SEGREGATION") * pl.col("VISITOR_COUNTS")).sum()
                / pl.col("VISITOR_COUNTS").sum()
            ).alias("W_MEAN_SEGREGATION"),
            # pl.col(
            #     [
            #         "AVG_TMEAN",
            #         "AVG_TMIN",
            #         "AVG_TMAX",
            #         "AVG_TMEAN_ANOM",
            #         "AVG_TMIN_ANOM",
            #         "AVG_TMAX_ANOM",
            #     ]
            # ).mean(),
        )
        .sort("DATE_RANGE_START")
    )

    plot_lines(axes[0, 0], df, ["NUM_CBGS"], ["NUM_CBGS"])
    axes[0, 0].set_title("#CBGs")
    plot_lines(
        axes[0, 1],
        df,
        ["VISITOR_COUNTS"],
        ["VISITOR_COUNTS"],
    )
    axes[0, 1].set_title("Mean visitors")
    plot_lines(
        axes[1, 0],
        df,
        ["MEAN_DISTANCE_FROM_CBG"],
        ["MEAN_DISTANCE_FROM_CBG"],
    )
    axes[1, 0].set_title("Mean distance")
    plot_lines(
        axes[1, 1],
        df,
        ["MEAN_SEGREGATION", "W_MEAN_SEGREGATION"],
        ["Unweighted", "Weighted"],
    )
    axes[1, 1].set_title("Mean segregation")

    # plot_lines(
    #     axes[0, 2], df, ["AVG_TMEAN", "AVG_TMIN", "AVG_TMAX"], ["TMEAN", "TMIN", "TMAX"]
    # )
    # axes[0, 2].set_title("Mean temperature")
    # plot_lines(
    #     axes[1, 2],
    #     df,
    #     ["AVG_TMEAN_ANOM", "AVG_TMIN_ANOM", "AVG_TMAX_ANOM"],
    #     ["TMEAN", "TMIN", "TMAX"],
    # )
    # axes[1, 2].set_title("Mean temperature anomaly")

    sns.despine(fig=fig)
    fig.suptitle(r"Aggregate CBG over time")
    fig.tight_layout()

    return fig


def plot_cbg_relations(cbgs: pl.DataFrame) -> Figure:
    fig, axes = plt.subplots(2, 2, layout="constrained", figsize=(8, 6))
    axes = axes.flatten()

    linear_cols = {"SEGREGATION"}  # everything else is log-scaled

    df = cbgs.with_columns(pl.col("VISITOR_COUNTS", "SEGREGATION").cast(pl.Float64))

    col_pairs = [
        ("DISTANCE_FROM_CBG", "VISITOR_COUNTS"),
        ("VISITOR_COUNTS", "SEGREGATION"),
        ("DISTANCE_FROM_CBG", "SEGREGATION"),
    ]

    def scale(col: str) -> str:
        return "linear" if col in linear_cols else "log"

    def make_bins(values: np.ndarray, col: str, n: int = 60) -> np.ndarray:
        lo, hi = values.min(), values.max()
        if scale(col) == "log":
            return np.logspace(np.log10(lo), np.log10(hi), n)
        return np.linspace(lo, hi, n)

    def fmt_p(p: float) -> str:
        if p == 0 or p < 1e-3:
            return "p < 0.001"
        return f"p = {p:.3f}"

    # Pass 1: compute every histogram and correlation
    hists = []
    for c1, c2 in col_pairs:
        sub = df.select(c1, c2).drop_nulls()
        sub = sub.filter(pl.col(c1).is_finite() & pl.col(c2).is_finite())
        # Only log-scaled columns need strictly positive values
        for c in (c1, c2):
            if scale(c) == "log":
                sub = sub.filter(pl.col(c) > 0)

        x, y = sub[c1].to_numpy(), sub[c2].to_numpy()
        rho, p = spearmanr(x, y)
        h, xe, ye = np.histogram2d(x, y, bins=[make_bins(x, c1), make_bins(y, c2)])
        hists.append((h, xe, ye, rho, p, len(x)))

    # One shared color scale across all panels
    vmax = max(h.max() for h, *_ in hists)
    norm = LogNorm(vmin=1, vmax=vmax)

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

    assert mesh, r"Mesh not defined, idk why ¯\_(ツ)_/¯"

    fig.colorbar(mesh, ax=axes, label="Count", shrink=0.9)
    fig.suptitle("Metric relationships")
    sns.despine(fig)
    return fig
