from pathlib import Path

import matplotlib.pyplot as plt
import polars as pl

from wpp import data, plotting

TEMPS = ["AVG_TMEAN", "AVG_TMIN", "AVG_TMAX"]
ANOMS = ["AVG_TMEAN_ANOM", "AVG_TMIN_ANOM", "AVG_TMAX_ANOM"]
T_LABELS = ["TMEAN", "TMIN", "TMAX"]
SG_VISITS = ["SafeGraph", "Visits"]


POI_HISTS = [
    {
        "cols": ["VISITOR_COUNTS", "VISITORS_FROM_CBGS"],
        "labels": SG_VISITS,
        "title": "Visitors",
        "xlabel": "Visitors per week",
        "log_x": True,
        "log_y": True,
    },
    {
        "cols": ["DISTANCE_FROM_HOME", "DISTANCE_FROM_CBGS"],
        "labels": SG_VISITS,
        "title": "Distance from home",
        "xlabel": "Distance (m)",
        "log_x": True,
        "log_y": True,
    },
    {
        "cols": TEMPS,
        "labels": T_LABELS,
        "title": "Weekly average temperature",
        "xlabel": "°C",
    },
    {
        "cols": ["NUM_HOME_GROUPS"],
        "title": "Number of CBGs",
        "xlabel": "Count",
        "log_y": True,
    },
    {
        "cols": ["MEDIAN_DWELL"],
        "title": "Median dwell time",
        "xlabel": "Minutes",
        "log_x": True,
        "log_y": True,
    },
    {
        "cols": ["SEGREGATION"],
        "title": "Segregation",
        "xlabel": "Index",
    },
    {
        "cols": ANOMS,
        "labels": T_LABELS,
        "title": "Weekly average temperature anomaly",
        "xlabel": "°C",
    },
]


POI_AGGS = [
    pl.col("ID_STORE").n_unique().alias("NUM_POIS"),
    pl.col("VISITORS_FROM_CBGS").sum(),
    pl.col("VISITOR_COUNTS").sum(),
    pl.col("DISTANCE_FROM_HOME").mean().alias("MEAN_DISTANCE_FROM_HOME"),
    pl.col("DISTANCE_FROM_CBGS").mean().alias("MEAN_DISTANCE_FROM_CBGS"),
    pl.col("SEGREGATION").mean().alias("MEAN_SEGREGATION"),
    (
        (pl.col("SEGREGATION") * pl.col("VISITORS_FROM_CBGS")).sum()
        / pl.col("VISITORS_FROM_CBGS").sum()
    ).alias("W_MEAN_SEGREGATION"),
    pl.col(*TEMPS, *ANOMS).mean(),
]


POI_LINES = [
    (["NUM_POIS"], "#POIs"),
    (["VISITOR_COUNTS", "VISITORS_FROM_CBGS"], "Total visitors", SG_VISITS),
    (
        ["MEAN_DISTANCE_FROM_HOME", "MEAN_DISTANCE_FROM_CBGS"],
        "Mean distance",
        SG_VISITS,
    ),
    (
        ["MEAN_SEGREGATION", "W_MEAN_SEGREGATION"],
        "Mean segregation",
        ["Unweighted", "Weighted"],
    ),
    (TEMPS, "Mean temperature", T_LABELS),
    (ANOMS, "Mean temperature anomaly", T_LABELS),
]


CBG_HISTS = [
    {
        "cols": ["VISITOR_COUNTS"],
        "title": "Visitors",
        "xlabel": "Visitors per week",
        "log_x": True,
        "log_y": True,
    },
    {
        "cols": ["DISTANCE_FROM_CBG"],
        "title": "Distance from home",
        "xlabel": "Distance (m)",
        "log_x": True,
        "log_y": True,
    },
    {
        "cols": ["NUM_DESTINATIONS"],
        "title": "Number of destinations",
        "xlabel": "Count",
        "log_y": True,
    },
    {
        "cols": ["SEGREGATION"],
        "title": "Segregation",
        "xlabel": "Index",
    },
]


CBG_AGGS = [
    pl.col("GEOID").n_unique().alias("NUM_CBGS"),
    pl.col("VISITOR_COUNTS").sum(),
    pl.col("DISTANCE_FROM_CBG").mean().alias("MEAN_DISTANCE_FROM_CBG"),
    pl.col("SEGREGATION").mean().alias("MEAN_SEGREGATION"),
    (
        (pl.col("SEGREGATION") * pl.col("VISITOR_COUNTS")).sum()
        / pl.col("VISITOR_COUNTS").sum()
    ).alias("W_MEAN_SEGREGATION"),
]


CBG_LINES = [
    (["NUM_CBGS"], "#CBGs"),
    (["VISITOR_COUNTS"], "Total visitors"),
    (["MEAN_DISTANCE_FROM_CBG"], "Mean distance"),
    (
        ["MEAN_SEGREGATION", "W_MEAN_SEGREGATION"],
        "Mean segregation",
        ["Unweighted", "Weighted"],
    ),
]


def save_figure(fig, path: Path) -> None:
    """Save and close a Matplotlib figure."""
    path.parent.mkdir(parents=True, exist_ok=True)
    fig.savefig(path, bbox_inches="tight")
    plt.close(fig)


def plot_cbg_analysis(
    cbgs_weekly: pl.DataFrame,
    cbg_seg_static: pl.DataFrame,
    figure_path: Path,
) -> None:
    """Create all descriptive CBG figures."""

    cbgs_agg = data.cbgs.agg_cbgs_weekly(cbgs_weekly).join(
        cbg_seg_static,
        on="GEOID",
        how="left",
    )

    fig = plotting.descriptive.plot_distributions(
        cbgs_weekly.with_columns(pl.col("NUM_DESTINATIONS").fill_null(0)),
        CBG_HISTS,
        title=r"Distributions per CBG $\times$ week",
        ncols=2,
    )
    save_figure(fig, figure_path / "cbg-week-distributions.png")

    fig = plotting.descriptive.plot_time_series(
        cbgs_weekly,
        CBG_AGGS,
        CBG_LINES,
        title="Aggregate CBG over time",
        ncols=2,
    )
    save_figure(fig, figure_path / "cbg-week-over-time.png")

    fig = plotting.pairwise_density.plot_pairwise_density(
        cbgs_weekly,
        col_pairs=[
            ("VISITOR_COUNTS", "DISTANCE_FROM_CBG"),
            ("NUM_DESTINATIONS", "DISTANCE_FROM_CBG"),
            ("NUM_DESTINATIONS", "VISITOR_COUNTS"),
            ("NUM_DESTINATIONS", "SEGREGATION"),
            ("DISTANCE_FROM_CBG", "SEGREGATION"),
            ("AVG_TMAX", "DISTANCE_FROM_CBG"),
            ("AVG_TMAX_ANOM", "DISTANCE_FROM_CBG"),
            ("AVG_TMAX", "SEGREGATION"),
            ("AVG_TMAX_ANOM", "SEGREGATION"),
        ],
        linear_cols={"SEGREGATION", "AVG_TMAX", "AVG_TMAX_ANOM"},
        title="CBG x Week metric relationships",
    )
    save_figure(fig, figure_path / "cbg-week-relations.png")

    fig = plotting.pairwise_density.plot_pairwise_density(
        cbgs_agg,
        col_pairs=[
            ("VISITOR_COUNTS", "DISTANCE_FROM_CBG"),
            ("NUM_DESTINATIONS", "DISTANCE_FROM_CBG"),
            ("NUM_DESTINATIONS", "VISITOR_COUNTS"),
            ("SEGREGATION", "SEGREGATION_STATIC"),
            ("NUM_DESTINATIONS", "SEGREGATION_STATIC"),
            ("DISTANCE_FROM_CBG", "SEGREGATION_STATIC"),
            ("VISITOR_COUNTS", "SEGREGATION_STATIC"),
        ],
        linear_cols={"SEGREGATION", "SEGREGATION_STATIC"},
        title="CBGs aggregated metric relationships",
    )
    save_figure(fig, figure_path / "cbgs-aggregated.png")


def plot_poi_analysis(
    pois_weekly: pl.DataFrame,
    poi_seg_static: pl.DataFrame,
    figure_path: Path,
) -> None:
    """Create all descriptive POI figures."""

    pois_agg = data.pois.agg_pois_weekly(pois_weekly).join(
        poi_seg_static,
        on="ID_STORE",
        how="left",
    )

    categories = data.pois.agg_pois_weekly(
        pois_weekly.join(
            poi_seg_static,
            on="ID_STORE",
            how="left",
        ),
        by=["CATEGORY", "NAICS_TITLE"],
        bonus_expr=[pl.col("SEGREGATION_STATIC").mean()],
    )

    fig = plotting.descriptive.plot_distributions(
        pois_weekly.with_columns(pl.col("NUM_HOME_GROUPS").fill_null(0)),
        POI_HISTS,
        title=r"Distributions per POI $\times$ week",
    )
    save_figure(fig, figure_path / "poi-week-distributions.png")

    fig = plotting.descriptive.plot_time_series(
        pois_weekly,
        POI_AGGS,
        POI_LINES,
        title="Aggregate POI over time",
    )
    save_figure(fig, figure_path / "poi-week-over-time.png")

    fig = plotting.pairwise_density.plot_pairwise_density(
        pois_weekly,
        col_pairs=[
            ("VISITOR_COUNTS", "VISITORS_FROM_CBGS"),
            ("DISTANCE_FROM_HOME", "DISTANCE_FROM_CBGS"),
            ("DISTANCE_FROM_HOME", "VISITOR_COUNTS"),
            ("DISTANCE_FROM_CBGS", "VISITORS_FROM_CBGS"),
            ("VISITORS_FROM_CBGS", "SEGREGATION"),
            ("DISTANCE_FROM_CBGS", "SEGREGATION"),
            ("DISTANCE_FROM_HOME", "MEDIAN_DWELL"),
            ("SEGREGATION", "MEDIAN_DWELL"),
            ("AVG_TMAX", "SEGREGATION"),
            ("AVG_TMAX_ANOM", "SEGREGATION"),
            ("AVG_TMAX", "DISTANCE_FROM_CBGS"),
            ("AVG_TMAX_ANOM", "DISTANCE_FROM_CBGS"),
            ("AVG_TMAX", "DISTANCE_FROM_HOME"),
            ("AVG_TMAX_ANOM", "DISTANCE_FROM_HOME"),
        ],
        linear_cols={
            "SEGREGATION",
            "MEDIAN_DWELL",
            "AVG_TMAX",
            "AVG_TMAX_ANOM",
        },
        title="POI x Week metric relationships",
    )
    save_figure(fig, figure_path / "poi-week-relations.png")

    fig = plotting.pairwise_density.plot_pairwise_density(
        pois_agg,
        col_pairs=[
            ("VISITOR_COUNTS", "VISITORS_FROM_CBGS"),
            ("DISTANCE_FROM_HOME", "DISTANCE_FROM_CBGS"),
            ("SEGREGATION", "SEGREGATION_STATIC"),
            ("DISTANCE_FROM_HOME", "VISITOR_COUNTS"),
            ("DISTANCE_FROM_CBGS", "VISITORS_FROM_CBGS"),
            ("VISITORS_FROM_CBGS", "SEGREGATION_STATIC"),
            ("DISTANCE_FROM_CBGS", "SEGREGATION_STATIC"),
            ("DISTANCE_FROM_HOME", "MEDIAN_DWELL"),
            ("SEGREGATION_STATIC", "MEDIAN_DWELL"),
        ],
        linear_cols={
            "SEGREGATION",
            "SEGREGATION_STATIC",
            "MEDIAN_DWELL",
        },
        title="Aggregated metric relationships",
    )
    save_figure(fig, figure_path / "pois-aggregated.png")

    fig = plotting.category_scatter.plot_category_scatter(categories)
    save_figure(fig, figure_path / "categories-aggregated.png")
