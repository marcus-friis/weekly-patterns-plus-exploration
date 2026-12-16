import lets_plot
import polars as pl
import pyfixest as pf
import seaborn as sns

from wpp import config, data, db
from wpp.plotting.plot_coefs import save_coef_plot

sns.set_theme(style="ticks")


def load_poi_df() -> pl.DataFrame:
    with db.get_con() as con:
        pois = data.pois.load_pois(con)
        poi_visits = data.pois.load_weekly_poi_visits(con)
        poi_seg = data.pois.load_weekly_poi_segregation(con)

    df = (
        poi_visits.filter(pl.col("DISTANCE_FROM_CBGS").is_not_null())
        .join(pois.select("ID_STORE", "CATEGORY", "POI_INCOME_QUARTILE"), on="ID_STORE")
        .with_columns(
            pl.col("DATE_RANGE_START").dt.iso_year().alias("YEAR"),
            pl.col("DATE_RANGE_START").dt.week().alias("WEEK_OF_YEAR"),
            pl.col("DISTANCE_FROM_CBGS").alias("DISTANCE"),
            pl.col("ID_STORE").alias("UNIT_ID"),
            pl.col("VISITORS_FROM_CBGS").alias("WEIGHT"),
            pl.col("POI_INCOME_QUARTILE").alias("INCOME_QUARTILE"),
        )
        .with_columns(
            (pl.col("YEAR") * 100 + pl.col("WEEK_OF_YEAR")).alias("YEAR_WEEK"),
            pl.col("AVG_TMAX")
            .bin_intervals(breaks, labels=labels)
            .alias("AVG_TMAX_BIN"),
            pl.col("AVG_TMAX_ANOM")
            .bin_intervals(breaks_anom, labels=labels_anom)
            .alias("AVG_TMAX_ANOM_BIN"),
        )
        .join(poi_seg, on=["ID_STORE", "DATE_RANGE_START"])
    )
    df = data.transformations.add_season(df)
    return df


def load_cbg_df() -> pl.DataFrame:
    with db.get_con() as con:
        cbgs = data.cbgs.load_cbgs(con)
        cbg_visits = data.cbgs.load_weekly_cbg_visits(con)
        cbg_seg = data.cbgs.load_weekly_cbg_segregation(con)

    df = (
        cbg_visits.join(cbgs.select("GEOID", "INCOME_QUARTILE"), on="GEOID")
        .with_columns(
            pl.col("DATE_RANGE_START").dt.iso_year().alias("YEAR"),
            pl.col("DATE_RANGE_START").dt.week().alias("WEEK_OF_YEAR"),
            pl.col("DISTANCE_FROM_CBG").alias("DISTANCE"),
            pl.col("GEOID").alias("UNIT_ID"),
            pl.col("VISITOR_COUNTS").alias("WEIGHT"),
        )
        .with_columns(
            (pl.col("YEAR") * 100 + pl.col("WEEK_OF_YEAR")).alias("YEAR_WEEK"),
            pl.col("AVG_TMAX")
            .bin_intervals(breaks, labels=labels)
            .alias("AVG_TMAX_BIN"),
            pl.col("AVG_TMAX_ANOM")
            .bin_intervals(breaks_anom, labels=labels_anom)
            .alias("AVG_TMAX_ANOM_BIN"),
        )
        .join(cbg_seg, on=["GEOID", "DATE_RANGE_START"])
    )
    df = data.transformations.add_season(df)
    return df


if __name__ == "__main__":
    figure_path = config.FIGURE_PATH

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

    breaks_anom = [-4, -2, -1, 1, 2, 4]
    labels_anom = ["<-4", "-4,-2", "-2,-1", "-1,1", "1,2", "2,4", "4+"]
    base_bin_anom = "-1,1"

    poi_df = load_poi_df()
    cbg_df = load_cbg_df()
    print("Data loaded!")

    poi_runs = [
        {
            "eq": f"SEGREGATION ~ i(AVG_TMAX_BIN, ref='{base_bin}')",
            "name": "poi-naive-segregation",
            "x_order": labels,
            "split": None,
            "weights": "VISITORS_FROM_CBGS",
        },
        {
            "eq": f"SEGREGATION ~ i(AVG_TMAX_BIN, ref='{base_bin}') | ID_STORE + DATE_RANGE_START",
            "name": "poi-strict-segregation",
            "x_order": labels,
            "split": None,
            "weights": "VISITORS_FROM_CBGS",
        },
        {
            "eq": f"SEGREGATION ~ i(AVG_TMAX_BIN, ref='{base_bin}') | CATEGORY + YEAR + WEEK_OF_YEAR",
            "name": "poi-baseline-segregation",
            "x_order": labels,
            "split": None,
            "weights": "VISITORS_FROM_CBGS",
        },
        {
            "eq": f"SEGREGATION ~ i(AVG_TMAX_BIN, ref='{base_bin}') | CATEGORY + YEAR + WEEK_OF_YEAR",
            "name": "poi-categories-segregation",
            "x_order": labels,
            "split": "CATEGORY",
            "weights": "VISITORS_FROM_CBGS",
        },
    ]

    models = []
    for r in poi_runs:
        for sample, f in config.POI_FILTERS.items():
            kw = {
                "data": poi_df.filter(f),
                "weights": r.get("weights"),
                "fsplit": r.get("split"),  # split or fsplit
                "vcov": {"CRV1": "YEAR_WEEK"},
            }
            m = pf.feols(  # pyright: ignore[reportCallIssue]
                r["eq"],
                **kw,
            )
            models.append(m)
            m.summary()
            save_coef_plot(
                m,
                figure_path / sample / "models" / f"{r['name']}.png",
                labels,
                base_bin,
            )

    # pf.etable(models)

    cbg_runs = [
        {
            "eq": f"SEGREGATION ~ i(AVG_TMAX_BIN, ref='{base_bin}') | CATEGORY + YEAR + WEEK_OF_YEAR",
            "name": "cbg-baseline-segregation",
            "x_order": labels,
            "split": None,
            "weights": "VISITOR_COUNTS",
        },
        {
            "eq": f"SEGREGATION ~ i(AVG_TMAX_BIN, ref='{base_bin}') | CATEGORY + YEAR + WEEK_OF_YEAR",
            "name": "cbg-categories-segregation",
            "x_order": labels,
            "split": "CATEGORY",
            "weights": "VISITOR_COUNTS",
        },
    ]

    for r in cbg_runs:
        df_raw = cbg_df
        filters = config.CBG_FILTERS

        for sample, f in filters.items():
            subfigure_path = figure_path / sample / "models"
            subfigure_path.mkdir(exist_ok=True, parents=True)

            df = df_raw.filter(f)
            kw = {
                "data": df,
                "weights": r.get("weights"),
                "fsplit": r.get("split"),  # split or fsplit
                "vcov": {"CRV1": "YEAR_WEEK"},
            }

            m = pf.feols(  # pyright: ignore[reportCallIssue]
                r["eq"],
                **kw,
            )
            m.summary()

            # fig, axes = plot_model(
            #     m,
            #     x=r["x"],
            #     x_ref=r["x_ref"],
            #     x_order=r["x_order"],
            #     group=r["group"],
            #     split=r["split"],
            # )

            fig = pf.iplot(m)  # pyright: ignore[reportCallIssue]
            fig.suptitle(r["name"])
            fig.savefig(
                subfigure_path / f"{r.get('name', 'unnamed')}.png",
                dpi=300,
                bbox_inches="tight",
            )
