import polars as pl
import seaborn as sns

from wpp import data, db, plotting
from wpp.config import DB_PATH, ROOT

FIGURE_PATH = ROOT / "figuresidek"
FIGURE_PATH.mkdir(exist_ok=True)

sns.set_theme(style="ticks")
pl.Config.set_engine_affinity("streaming")


FILTER_EXPR = pl.col("NUM_HOME_GROUPS").fill_null(0).mean().over("ID_STORE") > 100
# FILTER_EXPR = pl.lit(True)


def agg_categories(df: pl.DataFrame, by: str | list[str]) -> pl.DataFrame:
    aggs = [
        pl.len().alias("NUM_POIS"),
        pl.col("SEGREGATION").mean(),
        (
            (pl.col("SEGREGATION") * pl.col("VISITORS_FROM_CBGS")).sum()
            / pl.col("VISITORS_FROM_CBGS").sum()
        ).alias("W_SEGREGATION"),
        pl.col("VISITORS_FROM_CBGS").sum(),
        pl.col("VISITORS_FROM_CBGS").mean().alias("AVG_VISITS_FROM_CBGS"),
        (
            (pl.col("DISTANCE_FROM_CBGS") * pl.col("VISITORS_FROM_CBGS")).sum()
            / pl.col("VISITORS_FROM_CBGS").sum()
        ).alias("DISTANCE_FROM_CBGS"),
    ]

    if "AVG_TMAX" in df.columns:
        aggs.append(pl.col("AVG_TMAX").mean())

    return df.group_by(by).agg(aggs)


if __name__ == "__main__":
    # load and prepare data
    with db.get_con(DB_PATH, read_only=True) as con:
        pois_dim = data.load_pois(con)
        poi_visits_weekly = data.load_weekly_poi_visits(con)
        poi_segregation_weekly = data.load_weekly_poi_segregation(con)

    pois_weekly = (
        pois_dim.join(poi_visits_weekly, on="ID_STORE")
        .join(
            poi_segregation_weekly,
            on=["ID_STORE", "DATE_RANGE_START", "DATE_RANGE_END"],
            how="left",
        )
        .filter(FILTER_EXPR)
    )
    categories_weekly = agg_categories(pois_weekly, ["CATEGORY", "DATE_RANGE_START"])

    # plot POI x week distributions
    fig = plotting.descriptive.plot_poi_week_distributions(pois_weekly)
    fig.savefig(FIGURE_PATH / "poi-week-distributions.png")
    # plot POI aggregates over time
    fig = plotting.descriptive.plot_poi_week_over_time(pois_weekly)
    fig.savefig(FIGURE_PATH / "poi-week-over-time.png")
    # plot POI x week metric relationships
    fig = plotting.descriptive.plot_poi_relations(pois_weekly)
    fig.savefig(FIGURE_PATH / "poi-week-relations.png")
