from pathlib import Path

import matplotlib.pyplot as plt
import polars as pl
import pyfixest as pf
import seaborn as sns

from wpp import cache, data, db, plotting
from wpp.config import DB_PATH, ROOT

sns.set_theme(style="ticks")
pl.Config.set_engine_affinity("streaming")


type FilterType = pl.Expr | tuple[pl.Expr, ...]


@cache.cache
def load_data():
    # load and prepare data
    with db.get_con(DB_PATH, read_only=True) as con:
        pois_dim = data.load_pois(con)
        poi_visits_weekly = data.load_weekly_poi_visits(con)
        poi_segregation_weekly = data.load_weekly_poi_segregation(con)

    pois_weekly = pois_dim.join(poi_visits_weekly, on="ID_STORE").join(
        poi_segregation_weekly,
        on=["ID_STORE", "DATE_RANGE_START", "DATE_RANGE_END"],
        how="left",
    )
    return pois_weekly


def run(
    pois_weekly: pl.DataFrame, f: FilterType, exog: str, outcome: str, figure_path: Path
):
    figure_path.mkdir(exist_ok=True)
    pois_weekly = pois_weekly.filter(f)

    # plot POI x week distributions
    fig = plotting.descriptive.plot_poi_week_distributions(pois_weekly)
    fig.savefig(figure_path / "poi-week-distributions.png")
    # plot POI aggregates over time
    fig = plotting.descriptive.plot_poi_week_over_time(pois_weekly)
    fig.savefig(figure_path / "poi-week-over-time.png")
    # plot POI x week metric relationships
    fig = plotting.descriptive.plot_poi_relations(pois_weekly)
    fig.savefig(figure_path / "poi-week-relations.png")

    if exog.endswith("ANOM"):
        bins = [-float("inf"), -4, -2, -1, 1, 2, 4, float("inf")]
        labels = ["<-4", "-4,-2", "-2,-1", "-1,1", "1,2", "2,4", "4+"]
        base_bin = "-1,1"
    else:
        bins = [-float("inf"), 0, 5, 10, 15, 20, 25, 30, 35, float("inf")]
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

    pois_weekly = pois_weekly.with_columns(
        pl.col(exog).bin_intervals(bins[1:-1], labels=labels).alias("TBIN")
    )

    # plot tbin distribution
    fig = plotting.models.plot_tbin_distribution(
        pois_weekly, labels, {"Summer": {6, 7, 8}, "Winter": {1, 2, 12}}
    )
    fig.savefig(figure_path / "tbin-distribution.png")

    # binned model
    model_bins = pf.feols(
        f"{outcome} ~ C(TBIN, contr.treatment(base='{base_bin}')) | ID_STORE + DATE_RANGE_START",
        data=pois_weekly.select(
            "ID_STORE", "DATE_RANGE_START", outcome, "TBIN", "CELL_ID"
        ),
        vcov={"CRV1": "ID_STORE + CELL_ID"},
    )
    model_bins.summary()

    # SUMMER
    months = {6, 7, 8}
    model_summer = pf.feols(
        f"{outcome} ~ C(TBIN, contr.treatment(base='{base_bin}')) | ID_STORE + DATE_RANGE_START",
        data=pois_weekly.select(
            "ID_STORE", "DATE_RANGE_START", outcome, "TBIN", "CELL_ID"
        ).filter(pl.col("DATE_RANGE_START").dt.month().is_in(months)),
        vcov={"CRV1": "ID_STORE + CELL_ID"},
    )

    # WINTER
    months = {1, 2, 12}
    model_winter = pf.feols(
        f"{outcome} ~ C(TBIN, contr.treatment(base='{base_bin}')) | ID_STORE + DATE_RANGE_START",
        data=pois_weekly.select(
            "ID_STORE", "DATE_RANGE_START", outcome, "TBIN", "CELL_ID"
        ).filter(pl.col("DATE_RANGE_START").dt.month().is_in(months)),
        vcov={"CRV1": "ID_STORE + CELL_ID"},
    )

    fig, ax = plt.subplots()
    plotting.models.plot_model(
        model_summer, labels, base_bin, ax, label="Summer", offset=-0.15
    )
    plotting.models.plot_model(
        model_winter, labels, base_bin, ax, label="Winter", offset=0.15
    )
    plotting.models.plot_model(model_bins, labels, base_bin, ax, label="All", offset=0)
    ax.legend(frameon=False)
    ax.set_title(f"Fixed effect coef for\n{outcome} ~ {exog} | POI + WEEK")
    model_figure_path = figure_path / "models"
    model_figure_path.mkdir(exist_ok=True)
    fig.savefig(model_figure_path / f"{exog}~{outcome}-model-{str(f)}.png")


if __name__ == "__main__":
    figure_path = ROOT / "xdfiguresxd"
    exog = "AVG_TMAX_ANOM"
    outcome = "DISTANCE_FROM_CBGS"

    robustness_filters: list[FilterType] = [
        pl.lit(True),  # All rows
        (
            pl.col("NUM_HOME_GROUPS").fill_null(0).mean().over("ID_STORE") >= 5,
            pl.col("VISITORS_FROM_CBGS").mean().over("ID_STORE") >= 100,
        ),
        (
            pl.col("NUM_HOME_GROUPS").fill_null(0).mean().over("ID_STORE") >= 10,
            pl.col("VISITORS_FROM_CBGS").mean().over("ID_STORE") >= 200,
        ),
        (
            pl.col("NUM_HOME_GROUPS").fill_null(0).mean().over("ID_STORE") >= 20,
            pl.col("VISITORS_FROM_CBGS").mean().over("ID_STORE") >= 400,
        ),
        (
            pl.col("NUM_HOME_GROUPS").fill_null(0).mean().over("ID_STORE") >= 20,
            pl.col("VISITORS_FROM_CBGS").mean().over("ID_STORE") >= 1000,
        ),
    ]

    pois_weekly = load_data()

    for f in robustness_filters:
        run(
            pois_weekly=pois_weekly,
            f=f,
            exog=exog,
            outcome=outcome,
            figure_path=figure_path,
        )
