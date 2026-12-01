import matplotlib.pyplot as plt
import polars as pl

from wpp import config, db, plotting
from wpp.lol import data


def weighted_mean(
    metric: str,
    over: str,
) -> pl.Expr:
    return ((pl.col(metric) * pl.col(over)).sum() / pl.col(over).sum()).alias(metric)


if __name__ == "__main__":
    with db.get_con() as con:
        pois = data.load_pois(con)
        cbgs = data.load_cbgs(con)

        poi_visits = data.load_weekly_poi_visits(con)
        poi_segregation = data.load_weekly_poi_segregation(con)
        pois_weekly = pois.join(poi_visits, on="ID_STORE").join(
            poi_segregation,
            on=["ID_STORE", "DATE_RANGE_START", "DATE_RANGE_END"],
            how="left",
        )

        cbg_visits = data.load_weekly_cbg_visits(con)
        cbg_segregation = data.load_weekly_cbg_segregation(con)

        # od_weekly = data.load_weekly_od_flows(con)

    out = config.FIGURE_PATH / "hehe"
    out.mkdir(exist_ok=True)
    for fn, name in [
        (
            plotting.descriptive.plot_poi_week_distributions,
            "poi-week-distributions",
        ),
        (plotting.descriptive.plot_poi_week_over_time, "poi-week-over-time"),
        (plotting.descriptive.plot_poi_relations, "poi-week-relations"),
    ]:
        fig = fn(pois_weekly)
        fig.savefig(out / f"{name}.png", bbox_inches="tight")
        plt.close(fig)
