import polars as pl
import pyfixest as pf
import seaborn as sns

from wpp import config, data, db

sns.set_theme(style="ticks")


type FilterType = pl.Expr | tuple[pl.Expr, ...]


if __name__ == "__main__":
    figure_path = config.FIGURE_PATH
    figure_path.mkdir(parents=True, exist_ok=True)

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

    with db.get_con() as con:
        pois = data.pois.load_pois(con)
        poi_visits = data.pois.load_weekly_poi_visits(con)
        poi_seg = data.pois.load_weekly_poi_segregation(con)

    df = (
        poi_visits.filter(pl.col("DISTANCE_FROM_CBGS").is_not_null())
        .join(pois.select("ID_STORE", "CATEGORY", "POI_INCOME_QUARTILE"), on="ID_STORE")
        .with_columns(
            pl.col("DISTANCE_FROM_HOME").log().alias("LOG_DIST"),
            pl.col("DATE_RANGE_START").dt.iso_year().alias("YEAR"),
            pl.col("DATE_RANGE_START").dt.week().alias("WEEK_OF_YEAR"),
        )
        .with_columns(
            (pl.col("YEAR") * 100 + pl.col("WEEK_OF_YEAR")).alias("YEAR_WEEK"),
            pl.col("AVG_TMAX").bin_intervals(breaks, labels=labels).alias("HEAT_BIN"),
        )
        .join(poi_seg, on=["ID_STORE", "DATE_RANGE_START"])
    )
    print("Data loaded!")

    Y = "log(DISTANCE_FROM_CBGS)"
    X = "HEAT_BIN"
    X_REF = base_bin
    GROUP: str | None = "CATEGORY"
    SPLIT: str | None = None
    kw = {
        "data": df,
        "weights": "VISITORS_FROM_CBGS",
        "vcov": {"CRV1": "YEAR_WEEK"},
        "split": SPLIT,  # split or fsplit
    }

    if GROUP is None:
        m = pf.feols(  # pyright: ignore[reportCallIssue]
            f"{Y} ~ i({X}, ref='{X_REF}') | ID_STORE + WEEK_OF_YEAR + YEAR",
            **kw,
        )
    else:
        m = pf.feols(  # pyright: ignore[reportCallIssue]
            f"{Y} ~ i({X}, {GROUP}, ref='{X_REF}') | ID_STORE + {GROUP}:WEEK_OF_YEAR + {GROUP}:YEAR",
            **kw,
        )

    m.summary()

    # m = pf.feols(f"{Y} ~ i({X}, ref='{X_REF}') | ID_STORE + WEEK_OF_YEAR + YEAR", **kw)
    # m_split = pf.feols(
    #     f"{Y} ~ i({X}, ref='{X_REF}') | ID_STORE + WEEK_OF_YEAR + YEAR",
    #     fsplit=GROUP,  # or split
    #     **kw,
    # )
    # m_pool = pf.feols(
    #     f"{Y} ~ i({X}, CATEGORY, ref='{X_REF}') | ID_STORE + {GROUP}:WEEK_OF_YEAR + {GROUP}:YEAR",
    #     **kw,
    # )
