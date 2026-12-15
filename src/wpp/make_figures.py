from pathlib import Path

import matplotlib.pyplot as plt
import polars as pl
import seaborn as sns

from wpp import config, data, db, plotting

sns.set_theme(style="ticks")


SG_VISITS = ["SafeGraph", "Visits"]
TEMPS = ["AVG_TMEAN", "AVG_TMIN", "AVG_TMAX"]
ANOMS = ["AVG_TMEAN_ANOM", "AVG_TMIN_ANOM", "AVG_TMAX_ANOM"]
T_LABELS = ["TMEAN", "TMIN", "TMAX"]


def make_poi_figures(
    pois_weekly: pl.DataFrame, poi_seg_static: pl.DataFrame, figure_path: Path
):
    pois_agg = data.pois.agg_pois_weekly(pois_weekly).join(
        poi_seg_static, on="ID_STORE", how="left"
    )
    categories = data.pois.agg_pois_weekly(
        pois_weekly.join(poi_seg_static, on="ID_STORE", how="left"),
        by=["CATEGORY", "NAICS_TITLE"],
        bonus_expr=[pl.col("SEGREGATION_STATIC").mean()],
    )

    # plot poi x week
    fig = plotting.descriptive.plot_distributions(
        pois_weekly.with_columns(pl.col("NUM_HOME_GROUPS").fill_null(0)),
        [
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
            {"cols": ["SEGREGATION"], "title": "Segregation", "xlabel": "Index"},
            {
                "cols": ANOMS,
                "labels": T_LABELS,
                "title": "Weekly average temperature anomaly",
                "xlabel": "°C",
            },
        ],
        title=r"Distributions per POI $\times$ week",
    )
    fig.savefig(figure_path / "poi-week-distributions.png", bbox_inches="tight")
    plt.close(fig)

    fig = plotting.descriptive.plot_time_series(
        pois_weekly,
        [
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
        ],
        [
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
        ],
        title="Aggregate POI over time",
    )
    fig.savefig(figure_path / "poi-week-over-time.png", bbox_inches="tight")
    plt.close(fig)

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
        linear_cols={"SEGREGATION", "MEDIAN_DWELL", "AVG_TMAX", "AVG_TMAX_ANOM"},
        title="POI x Week metric relationships",
    )
    fig.savefig(figure_path / "poi-week-relations.png", bbox_inches="tight")
    plt.close(fig)

    # plot pois all time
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
        linear_cols={"SEGREGATION", "SEGREGATION_STATIC", "MEDIAN_DWELL"},
        title="Aggregated metric relationships",
    )
    fig.savefig(figure_path / "pois-aggregated.png", bbox_inches="tight")
    plt.close(fig)

    fig = plotting.category_scatter.plot_category_scatter(categories)
    fig.savefig(figure_path / "categories-aggregated.png", bbox_inches="tight")
    plt.close(fig)


def make_cbg_figures(
    cbgs_weekly: pl.DataFrame, cbg_seg_static: pl.DataFrame, figure_path: Path
):
    cbgs_agg = data.cbgs.agg_cbgs_weekly(cbgs_weekly).join(
        cbg_seg_static, on="GEOID", how="left"
    )

    fig = plotting.descriptive.plot_distributions(
        cbgs_weekly.with_columns(pl.col("NUM_DESTINATIONS").fill_null(0)),
        [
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
            {"cols": ["SEGREGATION"], "title": "Segregation", "xlabel": "Index"},
        ],
        title=r"Distributions per CBG $\times$ week",
        ncols=2,
    )
    fig.savefig(figure_path / "cbg-week-distributions.png", bbox_inches="tight")
    plt.close(fig)

    fig = plotting.descriptive.plot_time_series(
        cbgs_weekly,
        [
            pl.col("GEOID").n_unique().alias("NUM_CBGS"),
            pl.col("VISITOR_COUNTS").sum(),
            pl.col("DISTANCE_FROM_CBG").mean().alias("MEAN_DISTANCE_FROM_CBG"),
            pl.col("SEGREGATION").mean().alias("MEAN_SEGREGATION"),
            (
                (pl.col("SEGREGATION") * pl.col("VISITOR_COUNTS")).sum()
                / pl.col("VISITOR_COUNTS").sum()
            ).alias("W_MEAN_SEGREGATION"),
        ],
        [
            (["NUM_CBGS"], "#CBGs"),
            (["VISITOR_COUNTS"], "Total visitors"),
            (["MEAN_DISTANCE_FROM_CBG"], "Mean distance"),
            (
                ["MEAN_SEGREGATION", "W_MEAN_SEGREGATION"],
                "Mean segregation",
                ["Unweighted", "Weighted"],
            ),
        ],
        title="Aggregate CBG over time",
        ncols=2,
    )
    fig.savefig(figure_path / "cbg-week-over-time.png", bbox_inches="tight")
    plt.close(fig)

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
    fig.savefig(figure_path / "cbg-week-relations.png", bbox_inches="tight")
    plt.close(fig)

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
    fig.savefig(figure_path / "cbgs-aggregated.png", bbox_inches="tight")
    plt.close(fig)


if __name__ == "__main__":
    figure_path = config.FIGURE_PATH
    figure_path.mkdir(parents=True, exist_ok=True)

    type FilterType = pl.Expr | tuple[pl.Expr, ...]

    poi_filters: dict[str, FilterType] = {
        "all": pl.lit(True),
        "moderate": (
            pl.col("NUM_HOME_GROUPS").fill_null(0).mean().over("ID_STORE") >= 10,
            pl.col("VISITORS_FROM_CBGS").mean().over("ID_STORE") >= 200,
        ),
        "strict": (
            pl.col("NUM_HOME_GROUPS").fill_null(0).mean().over("ID_STORE") >= 20,
            pl.col("VISITORS_FROM_CBGS").mean().over("ID_STORE") >= 400,
        ),
    }

    cbg_filters: dict[str, FilterType] = {
        "all": pl.lit(True),
        "moderate": pl.col("VISITOR_COUNTS").mean().over("GEOID") >= 1000,
        "strict": pl.col("VISITOR_COUNTS").mean().over("GEOID") >= 10000,
    }

    # Load data
    with db.get_con() as con:
        pois_weekly = data.pois.load_pois_weekly(con)
        poi_seg_static = data.pois.load_static_poi_segregation(con)

        cbgs_weekly = data.cbgs.load_cbgs_weekly(con)
        cbg_seg_static = data.cbgs.load_static_cbg_segregation(con)

    pois_weekly = data.transformations.add_season(pois_weekly)
    cbgs_weekly = data.transformations.add_season(cbgs_weekly)

    for name, poi_filter in poi_filters.items():
        subfigure_path = figure_path / name
        subfigure_path.mkdir(parents=True, exist_ok=True)
        make_poi_figures(
            pois_weekly=pois_weekly.filter(poi_filter),
            poi_seg_static=poi_seg_static,
            figure_path=subfigure_path,
        )

    for name, cbg_filter in cbg_filters.items():
        subfigure_path = figure_path / name
        subfigure_path.mkdir(parents=True, exist_ok=True)
        make_cbg_figures(
            cbgs_weekly=cbgs_weekly.filter(cbg_filter),
            cbg_seg_static=cbg_seg_static,
            figure_path=subfigure_path,
        )
