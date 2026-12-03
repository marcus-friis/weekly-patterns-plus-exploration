from pathlib import Path

import polars as pl
import seaborn as sns

from wpp import config, data, db
from wpp.analysis.plot_analysis import plot_cbg_analysis, plot_poi_analysis
from wpp.analysis.run_models import run_poi_models

sns.set_theme(style="ticks")


type FilterType = pl.Expr | tuple[pl.Expr, ...]


EXOGS = [
    "AVG_TMAX_ANOM",
    "AVG_TMAX",
    "AVG_TMEAN_ANOM",
    "AVG_TMEAN",
]

OUTCOMES = [
    "DISTANCE_FROM_CBGS",
    "SEGREGATION",
]


def poi_filter(
    min_groups: int,
    min_visitors: int,
) -> tuple[pl.Expr, ...]:
    return (
        (pl.col("NUM_HOME_GROUPS").fill_null(0).mean().over("ID_STORE") >= min_groups),
        (pl.col("VISITORS_FROM_CBGS").mean().over("ID_STORE") >= min_visitors),
    )


POI_FILTERS: dict[str, FilterType] = {
    "all": pl.lit(True),
    # "groups5_visitors100": poi_filter(5, 100),
    # "groups10_visitors200": poi_filter(10, 200),
    # "groups20_visitors400": poi_filter(20, 400),
    # "groups20_visitors1000": poi_filter(20, 1000),
}


def run_cbg_analysis(figure_path: Path) -> None:
    with db.get_con() as con:
        cbgs_weekly = data.cbgs.load_cbgs_weekly(con)
        cbg_seg_static = data.cbgs.load_static_cbg_segregation(con)

    plot_cbg_analysis(
        cbgs_weekly=cbgs_weekly,
        cbg_seg_static=cbg_seg_static,
        figure_path=figure_path / "cbgs",
    )


def run_poi_analysis(figure_path: Path) -> None:
    with db.get_con() as con:
        pois_weekly = data.pois.load_pois_weekly(con)
        poi_seg_static = data.pois.load_static_poi_segregation(con)

    for filter_name, filter_expr in POI_FILTERS.items():
        filtered = pois_weekly.filter(filter_expr)

        if filtered.is_empty():
            print(f"[{filter_name}] no rows after filtering, skipping")
            continue

        output_path = figure_path / "pois" / filter_name
        print(f"[{filter_name}] {filtered.height:,} POI-week rows")

        plot_poi_analysis(
            pois_weekly=filtered,
            poi_seg_static=poi_seg_static,
            figure_path=output_path,
        )

        run_poi_models(
            pois_weekly=filtered,
            exogs=EXOGS,
            outcomes=OUTCOMES,
            output_path=output_path,
        )


def main() -> None:
    figure_path = config.FIGURE_PATH
    figure_path.mkdir(parents=True, exist_ok=True)

    run_cbg_analysis(figure_path)
    run_poi_analysis(figure_path)


if __name__ == "__main__":
    main()
