from collections.abc import Sequence
from pathlib import Path

import matplotlib.pyplot as plt
import polars as pl
import pyfixest as pf
import seaborn as sns

from wpp import cache, config, data, db, plotting

sns.set_theme(style="ticks")


type FilterType = pl.Expr | tuple[pl.Expr, ...]

SEASONS: dict[str, set[int]] = {"Summer": {6, 7, 8}, "Winter": {1, 2, 12}}
MODEL_COLS = ["ID_STORE", "DATE_RANGE_START", "TBIN", "CELL_ID"]


@cache.cache
def load_pois_weekly() -> pl.DataFrame:
    with db.get_con(config.DB_PATH, read_only=True) as con:
        pois_dim = data.pois.load_pois(con)
        poi_visits_weekly = data.pois.load_weekly_poi_visits(con)
        poi_segregation_weekly = data.pois.load_weekly_poi_segregation(con)

    return pois_dim.join(poi_visits_weekly, on="ID_STORE").join(
        poi_segregation_weekly,
        on=["ID_STORE", "DATE_RANGE_START", "DATE_RANGE_END"],
        how="left",
    )


@cache.cache
def load_cbgs_weekly() -> pl.DataFrame:
    with db.get_con(
        config.DB_PATH,
        read_only=True,
    ) as con:
        cbgs_dim = data.cbgs.load_cbgs(con)
        cbg_visits = data.cbgs.load_weekly_cbg_visits(con)
        cbg_segregation = data.cbgs.load_weekly_cbg_segregation(con)

    return cbgs_dim.join(
        cbg_visits,
        on="GEOID",
    ).join(
        cbg_segregation,
        on=[
            "GEOID",
            "DATE_RANGE_START",
            "DATE_RANGE_END",
        ],
        how="left",
    )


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


def run(
    pois_weekly: pl.DataFrame,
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

    # descriptive plots (independent of exog/outcome, so made once per filter)
    if plot_descriptive:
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

    seasonal = {
        season: fit_binned(
            binned.filter(pl.col("DATE_RANGE_START").dt.month().is_in(months)),
            outcome,
            base_bin,
        )
        for season, months in SEASONS.items()
    }

    # coefficient plot
    fig, ax = plt.subplots()
    offsets = {"Summer": -0.15, "Winter": 0.15}
    for season, model in seasonal.items():
        plotting.models.plot_model(
            model, labels, base_bin, ax, label=season, offset=offsets[season]
        )
    plotting.models.plot_model(model_all, labels, base_bin, ax, label="All", offset=0)
    ax.legend(frameon=False)
    ax.set_title(f"Fixed effect coef\n{outcome} ~ {exog} | POI + WEEK")
    fig.savefig(model_path / f"{exog}~{outcome}-model.png", bbox_inches="tight")
    plt.close(fig)


def plot_cbgs(
    cbgs_weekly: pl.DataFrame,
    figure_path: Path,
) -> None:
    out = figure_path / "cbgs"
    out.mkdir(parents=True, exist_ok=True)

    for fn, name in [
        (
            plotting.descriptive.plot_cbgs_weekly,
            "cbg-week-over-time",
        ),
        (
            plotting.descriptive.plot_cbg_week_distributions,
            "cbg-week-distributions",
        ),
    ]:
        fig = fn(cbgs_weekly)
        fig.savefig(
            out / f"{name}.png",
            bbox_inches="tight",
        )
        plt.close(fig)

    distributions = [
        (
            "VISITOR_COUNTS",
            "Outbound visitors",
            True,
            "weekly-visitors",
        ),
        (
            "DISTANCE_FROM_CBG",
            "Distance traveled (m)",
            True,
            "weekly-distance",
        ),
        (
            "NUM_DESTINATIONS",
            "Number of destination CBGs",
            True,
            "weekly-destinations",
        ),
        (
            "SEGREGATION",
            "Experienced segregation",
            False,
            "weekly-experienced-segregation",
        ),
    ]

    for column, ylabel, log_scale, name in distributions:
        fig = plotting.descriptive.plot_weekly_distribution(
            cbgs_weekly,
            column,
            ylabel=ylabel,
            log_scale=log_scale,
        )

        fig.savefig(
            out / f"{name}.png",
            bbox_inches="tight",
        )
        plt.close(fig)


if __name__ == "__main__":
    figure_path = config.FIGURE_PATH

    # CBG analysis
    cbgs_weekly = load_cbgs_weekly()
    print(cbgs_weekly)

    plot_cbgs(
        cbgs_weekly=cbgs_weekly,
        figure_path=figure_path,
    )

    import sys

    sys.exit(1)

    # POI analysis
    exogs = ["AVG_TMAX_ANOM", "AVG_TMAX"]
    outcomes = ["DISTANCE_FROM_CBGS", "SEGREGATION", "VISITOR_COUNTS"]

    def poi_filter(min_groups: int, min_visitors: int) -> tuple[pl.Expr, ...]:
        return (
            pl.col("NUM_HOME_GROUPS").fill_null(0).mean().over("ID_STORE")
            >= min_groups,
            pl.col("VISITORS_FROM_CBGS").mean().over("ID_STORE") >= min_visitors,
        )

    filters: dict[str, FilterType] = {
        "all": pl.lit(True),
        "groups5_visitors100": poi_filter(5, 100),
        "groups10_visitors200": poi_filter(10, 200),
        "groups20_visitors400": poi_filter(20, 400),
        "groups20_visitors1000": poi_filter(20, 1000),
    }

    figure_path.mkdir(parents=True, exist_ok=True)
    pois_weekly = load_pois_weekly()

    for name, f in filters.items():
        run(
            pois_weekly=pois_weekly,
            f=f,
            exogs=exogs,
            outcomes=outcomes,
            figure_path=figure_path,
            filter_name=name,
            plot_descriptive=True,
        )
