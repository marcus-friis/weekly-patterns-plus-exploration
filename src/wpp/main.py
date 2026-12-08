from collections.abc import Sequence
from pathlib import Path

import matplotlib.pyplot as plt
import polars as pl
import pyfixest as pf
import seaborn as sns

from wpp import config, data, db, make_figures, plotting

sns.set_theme(style="ticks")


type FilterType = pl.Expr | tuple[pl.Expr, ...]

SEASONS: dict[str, set[int]] = {"Summer": {6, 7, 8}, "Winter": {1, 2, 12}}
MODEL_COLS = ["ID_STORE", "DATE_RANGE_START", "TBIN", "CELL_ID"]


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
    plot_descriptive: bool = False,
) -> None:
    # one output folder per filter so runs don't overwrite each other
    out = figure_path / filter_name
    (out / "models").mkdir(parents=True, exist_ok=True)

    pois_weekly = pois_weekly.filter(f)
    if pois_weekly.is_empty():
        print(f"[{filter_name}] no rows after filtering, skipping")
        return

    if plot_descriptive:
        make_figures.make_poi_figures(
            pois_weekly=pois_weekly, poi_seg_static=poi_seg_static, figure_path=out
        )

    for exog in exogs:
        # temperature bins (depend on exog only, so binned once per exog)
        breaks, labels, base_bin = data.transformations.get_bins(exog)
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
    plot_descriptive: bool = False,
) -> None:
    # one output folder per filter so runs don't overwrite each other
    out = figure_path / filter_name
    (out / "models").mkdir(parents=True, exist_ok=True)

    cbgs_weekly = cbgs_weekly.filter(f)
    if cbgs_weekly.is_empty():
        print(f"[{filter_name}] no rows after filtering, skipping")
        return

    if plot_descriptive:
        make_figures.make_cbg_figures(
            cbgs_weekly=cbgs_weekly, cbg_seg_static=cbg_seg_static, figure_path=out
        )

    for exog in exogs:
        # temperature bins (depend on exog only, so binned once per exog)
        breaks, labels, base_bin = data.transformations.get_bins(exog)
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

    pois_weekly = data.transformations.add_season(pois_weekly)
    cbgs_weekly = data.transformations.add_season(cbgs_weekly)

    # filters
    def poi_filter(min_groups: int, min_visitors: int) -> tuple[pl.Expr, ...]:
        return (
            pl.col("NUM_HOME_GROUPS").fill_null(0).mean().over("ID_STORE")
            >= min_groups,
            pl.col("VISITORS_FROM_CBGS").mean().over("ID_STORE") >= min_visitors,
        )

    robustness_filters: dict[str, FilterType] = {
        "all": pl.lit(True),
        "groups5_visitors100": poi_filter(5, 100),
        # "groups10_visitors200": poi_filter(10, 200),
        # "groups20_visitors400": poi_filter(20, 400),
        # "groups20_visitors1000": poi_filter(20, 1000),
    }

    subgroup_filters: list[tuple[str, FilterType, float]] = [
        ("Q1", pl.col("POI_INCOME_DECILE") == 1, -0.15),
        ("Q10", pl.col("POI_INCOME_DECILE") == 10, 0.15),
    ]

    subfigure_filters: list[tuple[str, FilterType]] = [
        (
            "All",
            pl.lit(True),
        ),
        (
            "Winter",
            pl.col("SEASON") == "Winter",
        ),
        (
            "Summer",
            pl.col("SEASON") == "Summer",
        ),
    ]

    # model
    for exog in exogs:
        for outcome in outcomes:
            breaks, labels, base_bin = data.transformations.get_bins(exog)
            pois_weekly = pois_weekly.with_columns(
                pl.col(exog).bin_intervals(breaks, labels=labels).alias("TBIN")
            )
            cbgs_weekly = cbgs_weekly.with_columns(
                pl.col(exog).bin_intervals(breaks, labels=labels).alias("TBIN")
            )

            n_axes = len(subfigure_filters)
            fig, axes = plt.subplots(
                1, n_axes, sharex=True, sharey=True, figsize=(5 * n_axes, 5)
            )

            model_spec = (
                f"{outcome} ~ i(TBIN, ref='{base_bin}') | ID_STORE + DATE_RANGE_START"
            )
            fig.suptitle(f"\n{model_spec}")
            for i, ax in enumerate(axes):
                subfigure_label, subfigure_filter = subfigure_filters[i]
                subfigure_df = pois_weekly.filter(subfigure_filter)
                ax.set_title(subfigure_label)

                m = pf.feols(  # pyright: ignore[reportCallIssue]
                    model_spec,
                    data=subfigure_df.select(
                        "TBIN", outcome, "ID_STORE", "DATE_RANGE_START", "CELL_ID"
                    ).drop_nulls(),
                    vcov={"CRV1": "ID_STORE + CELL_ID"},
                    lean=True,
                )
                plotting.models.plot_model(
                    m, labels, base_bin, ax, f"All, $n={m._N:,}$", 0
                )

                for group_label, group_filter, offset in subgroup_filters:
                    group_df = subfigure_df.filter(group_filter)

                    m = pf.feols(  # pyright: ignore[reportCallIssue]
                        model_spec,
                        data=group_df.select(
                            "TBIN", outcome, "ID_STORE", "DATE_RANGE_START", "CELL_ID"
                        ).drop_nulls(),
                        vcov={"CRV1": "ID_STORE + CELL_ID"},
                        lean=True,
                    )
                    plotting.models.plot_model(
                        m, labels, base_bin, ax, f"{group_label}, $n={m._N:,}$", offset
                    )

                ax.legend(frameon=False)

            fig.savefig(figure_path / f"{exog}-{outcome}-poi.png")
