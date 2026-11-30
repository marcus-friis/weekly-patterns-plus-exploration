from collections.abc import Sequence

import matplotlib.pyplot as plt
import polars as pl
import pyfixest as pf

from wpp import cache, config, data, db, plotting


@cache.cache
def load_daily() -> pl.DataFrame:
    with db.get_con() as con:
        df = (
            con.sql("""
        SELECT d.*, t.*
        FROM visits_daily d
        JOIN pois p ON d.ID_STORE = p.ID_STORE
        LEFT JOIN prism_t_daily t ON p.CELL_ID = t.CELL_ID AND d.DATE = t.DATE
        """)
            .pl()
            .with_columns(
                (pl.col("TMIN") - pl.col("TMIN_NORM")).alias("TMIN_ANOM"),
                (pl.col("TMEAN") - pl.col("TMEAN_NORM")).alias("TMEAN_ANOM"),
                (pl.col("TMAX") - pl.col("TMAX_NORM")).alias("TMAX_ANOM"),
            )
        )
    return df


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


if __name__ == "__main__":
    daily = load_daily()
    with db.get_con() as con:
        pois = data.load_pois(con)

    df = daily.join(pois, on="ID_STORE")

    exog = "TMAX_ANOM"
    outcome = "VISITS"

    breaks, labels, base_bin = get_bins(exog)
    df = df.with_columns(
        pl.col(exog).bin_intervals(breaks, labels=labels).alias("TBIN")
    )

    model = pf.feols(  # pyright: ignore[reportCallIssue]
        f"{outcome} ~ C(TBIN, contr.treatment(base='{base_bin}')) | ID_STORE + DATE",
        data=df.select("TBIN", "ID_STORE", "DATE", "CELL_ID", outcome),
        vcov={"CRV1": "ID_STORE + CELL_ID"},
    )

    model.summary()

    fig, ax = plt.subplots()
    plotting.models.plot_model(model, labels, base_bin, ax)
    fig_path = config.FIGURE_PATH / "pois-daily"
    fig_path.mkdir(exist_ok=True)
    fig.savefig(fig_path / "model.png")
    plt.close(fig)

    fig, ax = plt.subplots()

    step = 0.15
    groups = sorted(df.partition_by("CATEGORY", as_dict=True).items())
    n_groups = len(groups)

    for i, ((cat,), g) in enumerate(groups):
        offset = (i - (n_groups - 1) / 2) * step
        m = pf.feols(  # pyright: ignore[reportCallIssue]
            f"{outcome} ~ C(TBIN, contr.treatment(base='{base_bin}')) | ID_STORE + DATE",
            data=g.select("TBIN", "ID_STORE", "DATE", "CELL_ID", outcome),
            vcov={"CRV1": "ID_STORE + CELL_ID"},
        )
        plotting.models.plot_model(m, labels, base_bin, ax, label=cat, offset=offset)

    ax.legend()
    fig.savefig(fig_path / "model_by_category.png")
    plt.close(fig)
