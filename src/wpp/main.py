from collections.abc import Sequence
from pathlib import Path

import matplotlib.pyplot as plt
import polars as pl
import pyfixest as pf
import seaborn as sns

from wpp import config, data, db, plotting

sns.set_theme(style="ticks")


type FilterType = pl.Expr | tuple[pl.Expr, ...]

SEASONS: dict[str, set[int]] = {"Summer": {6, 7, 8}, "Winter": {1, 2, 12}}
INCOME_QUARTILES: dict[str, set[int]] = {"low": {1}, "high": {4}}
MODEL_COLS = ["ID_STORE", "DATE_RANGE_START", "TBIN", "CELL_ID"]

TEMPS = ["AVG_TMEAN", "AVG_TMIN", "AVG_TMAX"]
ANOMS = ["AVG_TMEAN_ANOM", "AVG_TMIN_ANOM", "AVG_TMAX_ANOM"]
T_LABELS = ["TMEAN", "TMIN", "TMAX"]
SG_VISITS = ["SafeGraph", "Visits"]


def get_bins(exog: str) -> tuple[Sequence[float], list[str], str]:
    """Return (interior breakpoints, labels, base bin) for the exogenous variable."""
    if exog.endswith("ANOM"):
        breaks = [-4, -2, -1, 1, 2, 4]
        labels = ["<-4", "-4,-2", "-2,-1", "-1,1", "1,2", "2,4", "4+"]
        base_bin = "-1,1"
    else:
        breaks = [0, 5, 10, 15, 20, 25, 30, 35]
        labels = [
            "<0",
            "0-5",
            "5-10",
            "10-15",
            "15-20",
            "20-25",
            "25-30",
            "30-35",
            "35+",
        ]
        base_bin = "15-20"
    return breaks, labels, base_bin


def fit_binned(df: pl.DataFrame, outcome: str, base_bin: str):
    return pf.feols(  # pyright: ignore[reportCallIssue]
        f"{outcome} ~ C(TBIN, contr.treatment(base='{base_bin}')) | ID_STORE + DATE_RANGE_START",
        data=df.select(*MODEL_COLS, outcome)
        .drop_nulls()
        .with_columns(pl.col(outcome).cast(pl.Float64)),
        vcov={"CRV1": "ID_STORE + CELL_ID"},
        lean=True,
    )


def run_pois(
    pois_weekly: pl.DataFrame,
    poi_seg_static: pl.DataFrame,
    f: FilterType,
    exogs: Sequence[str],
    outcomes: Sequence[str],
    figure_path: Path,
    filter_name: str,
    *,
    plot_descriptive: bool = True,
    run_models: bool = True,
) -> None:
    # one output folder per filter so runs don't overwrite each other
    out = figure_path / filter_name
    (out / "models").mkdir(parents=True, exist_ok=True)

    pois_weekly = pois_weekly.filter(f)
    if pois_weekly.is_empty():
        print(f"[{filter_name}] no rows after filtering, skipping")
        return

    pois_agg = data.pois.agg_pois_weekly(pois_weekly).join(
        poi_seg_static, on="ID_STORE", how="left"
    )
    categories = data.pois.agg_pois_weekly(
        pois_weekly.join(poi_seg_static, on="ID_STORE", how="left"),
        by=["CATEGORY", "NAICS_TITLE"],
        bonus_expr=[pl.col("SEGREGATION_STATIC").mean()],
    )

    # descriptive plots (independent of exog/outcome, so made once per filter)
    if plot_descriptive:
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
        fig.savefig(out / "poi-week-distributions.png", bbox_inches="tight")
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
        fig.savefig(out / "poi-week-over-time.png", bbox_inches="tight")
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
        fig.savefig(out / "poi-week-relations.png", bbox_inches="tight")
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
        fig.savefig(out / "pois-aggregated.png", bbox_inches="tight")
        plt.close(fig)

        fig = plotting.category_scatter.plot_category_scatter(categories)
        fig.savefig(out / "categories-aggregated.png", bbox_inches="tight")
        plt.close(fig)

    if run_models:
        for exog in exogs:
            # temperature bins (depend on exog only, so binned once per exog)
            breaks, labels, base_bin = get_bins(exog)
            binned = pois_weekly.with_columns(
                pl.col(exog).bin_intervals(breaks, labels=labels).alias("TBIN")
            )

            fig = plotting.models.plot_tbin_distribution(binned, labels, SEASONS)
            fig.savefig(out / f"tbin-distribution-{exog}.png", bbox_inches="tight")
            plt.close(fig)

            for outcome in outcomes:
                print(f"[{filter_name}] {exog} -> {outcome}")
                run_model(binned, exog, outcome, labels, base_bin, out / "models")


def run_cbgs(
    cbgs_weekly: pl.DataFrame,
    cbg_seg_static: pl.DataFrame,
    f: FilterType,
    exogs: Sequence[str],
    outcomes: Sequence[str],
    figure_path: Path,
    filter_name: str,
    *,
    plot_descriptive: bool = True,
    run_models: bool = True,
) -> None:
    # one output folder per filter so runs don't overwrite each other
    out = figure_path / filter_name
    (out / "models").mkdir(parents=True, exist_ok=True)

    cbgs_weekly = cbgs_weekly.filter(f)
    if cbgs_weekly.is_empty():
        print(f"[{filter_name}] no rows after filtering, skipping")
        return

    cbgs_agg = data.cbgs.agg_cbgs_weekly(cbgs_weekly).join(
        cbg_seg_static, on="GEOID", how="left"
    )

    if plot_descriptive:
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

    if run_models:
        for exog in exogs:
            # temperature bins (depend on exog only, so binned once per exog)
            breaks, labels, base_bin = get_bins(exog)
            binned = cbgs_weekly.with_columns(
                pl.col(exog).bin_intervals(breaks, labels=labels).alias("TBIN")
            )

            fig = plotting.models.plot_tbin_distribution(binned, labels, SEASONS)
            fig.savefig(out / f"tbin-distribution-{exog}.png", bbox_inches="tight")
            plt.close(fig)

            for outcome in outcomes:
                print(f"[{filter_name}] {exog} -> {outcome}")
                run_model(binned, exog, outcome, labels, base_bin, out / "models")


def run_model(
    binned: pl.DataFrame,
    exog: str,
    outcome: str,
    labels: list[str],
    base_bin: str,
    model_path: Path,
) -> None:
    # models: all rows + each season
    model_all = fit_binned(binned, outcome, base_bin)
    model_all.summary()

    income_groups = {
        ig: fit_binned(
            binned.filter(pl.col("POI_INCOME_QUARTILE") == ig),
            outcome,
            base_bin,
        )
        for ig in [1, 4]
    }

    # coefficient plot
    fig, ax = plt.subplots()
    offsets = {1: -0.15, 4: 0.15}
    for ig, model in income_groups.items():
        plotting.models.plot_model(
            model, labels, base_bin, ax, label=f"Q{ig}", offset=offsets[ig]
        )
    plotting.models.plot_model(model_all, labels, base_bin, ax, label="All", offset=0)
    ax.legend(frameon=False)
    ax.set_title(f"Fixed effect coef\n{outcome} ~ {exog} | POI + WEEK")
    fig.savefig(model_path / f"{exog}~{outcome}-model.png", bbox_inches="tight")
    plt.close(fig)


# def run_model(
#     binned: pl.DataFrame,
#     exog: str,
#     outcome: str,
#     labels: list[str],
#     base_bin: str,
#     model_path: Path,
# ) -> None:
#     # models: all rows + each season
#     model_all = fit_binned(binned, outcome, base_bin)
#     model_all.summary()
#
#     seasonal = {
#         season: fit_binned(
#             binned.filter(pl.col("DATE_RANGE_START").dt.month().is_in(months)),
#             outcome,
#             base_bin,
#         )
#         for season, months in SEASONS.items()
#     }
#
#     # coefficient plot
#     fig, ax = plt.subplots()
#     offsets = {"Summer": -0.15, "Winter": 0.15}
#     for season, model in seasonal.items():
#         plotting.models.plot_model(
#             model, labels, base_bin, ax, label=season, offset=offsets[season]
#         )
#     plotting.models.plot_model(model_all, labels, base_bin, ax, label="All", offset=0)
#     ax.legend(frameon=False)
#     ax.set_title(f"Fixed effect coef\n{outcome} ~ {exog} | POI + WEEK")
#     fig.savefig(model_path / f"{exog}~{outcome}-model.png", bbox_inches="tight")
#     plt.close(fig)


if __name__ == "__main__":
    figure_path = config.FIGURE_PATH
    figure_path.mkdir(parents=True, exist_ok=True)

    exogs = ["AVG_TMAX_ANOM", "AVG_TMAX", "AVG_TMEAN_ANOM", "AVG_TMEAN"]
    outcomes = ["DISTANCE_FROM_CBGS", "SEGREGATION"]

    # Load data
    with db.get_con() as con:
        pois_weekly = data.pois.load_pois_weekly(con)
        poi_seg_static = data.pois.load_static_poi_segregation(con)

        cbgs_weekly = data.cbgs.load_cbgs_weekly(con)
        cbg_seg_static = data.cbgs.load_static_cbg_segregation(con)

    # Filters
    def poi_filter(min_groups: int, min_visitors: int) -> tuple[pl.Expr, ...]:
        return (
            pl.col("NUM_HOME_GROUPS").fill_null(0).mean().over("ID_STORE")
            >= min_groups,
            pl.col("VISITORS_FROM_CBGS").mean().over("ID_STORE") >= min_visitors,
        )

    poi_filters: dict[str, FilterType] = {
        "all": pl.lit(True),
        # "groups5_visitors100": poi_filter(5, 100),
        # "groups10_visitors200": poi_filter(10, 200),
        # "groups20_visitors400": poi_filter(20, 400),
        # "groups20_visitors1000": poi_filter(20, 1000),
    }

    cbg_filters: dict[str, FilterType] = {
        "all": pl.lit(True),
    }

    for name, f in poi_filters.items():
        run_pois(
            pois_weekly=pois_weekly,
            poi_seg_static=poi_seg_static,
            f=f,
            exogs=exogs,
            outcomes=outcomes,
            figure_path=figure_path,
            filter_name=name,
            plot_descriptive=True,
            run_models=True,
        )

    for name, f in cbg_filters.items():
        run_cbgs(
            cbgs_weekly=cbgs_weekly,
            cbg_seg_static=cbg_seg_static,
            f=f,
            exogs=exogs,
            outcomes=outcomes,
            figure_path=figure_path,
            filter_name=name,
            plot_descriptive=True,
            run_models=True,
        )
