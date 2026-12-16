from typing import Literal

import polars as pl
from duckdb import DuckDBPyConnection

from wpp import segregation
from wpp.cache import cache

type IncomeGroupCol = Literal["INCOME_QUARTILE", "INCOME_DECILE"]


@cache
def load_pois_weekly(
    con: DuckDBPyConnection,
    segregation_fn=segregation.compute_segregation,
    income_group_col: IncomeGroupCol = "INCOME_QUARTILE",
) -> pl.DataFrame:
    pois_dim = load_pois(con)
    poi_visits_weekly = load_weekly_poi_visits(con)
    poi_segregation_weekly = load_weekly_poi_segregation(
        con, segregation_fn=segregation_fn, income_group_col=income_group_col
    )

    return pois_dim.join(poi_visits_weekly, on="ID_STORE").join(
        poi_segregation_weekly,
        on=["ID_STORE", "DATE_RANGE_START", "DATE_RANGE_END"],
        how="left",
    )


@cache
def load_pois(
    con: DuckDBPyConnection,
) -> pl.DataFrame:
    query = """
    SELECT
        c.CBSA_NAME,
        c.CBSA_NAME_FULL,
        p.*,
        bg.COUNTYFP,
        bg.INCOME_QUARTILE AS POI_INCOME_QUARTILE,
        bg.INCOME_DECILE AS POI_INCOME_DECILE,
        p.SUB_CATEGORY AS NAICS_TITLE,
        COALESCE(nc.CATEGORY, 'Other') AS CATEGORY
    FROM pois p
    JOIN cbsa c
        ON p.CBSAFP = c.CBSAFP
    JOIN cbgs bg
        ON p.POI_GEOID = bg.GEOID
    LEFT JOIN naics_categories nc
        ON p.NAICS_CODE = nc.NAICS_CODE
    """

    return con.sql(query).pl()


@cache
def load_weekly_poi_visits(
    con: DuckDBPyConnection,
) -> pl.DataFrame:
    query = """
    WITH cbg_distances AS (
        SELECT
            DATE_RANGE_START, DATE_RANGE_END, ID_STORE,
            COUNT(*) AS NUM_HOME_GROUPS,
            SUM(VISITORS_FROM_CBG) AS VISITORS_FROM_CBGS,
            SUM(DISTANCE_FROM_CBG * VISITORS_FROM_CBG) / SUM(VISITORS_FROM_CBG) AS DISTANCE_FROM_CBGS
        FROM cbg_visits
        GROUP BY DATE_RANGE_START, DATE_RANGE_END, ID_STORE
    )
    SELECT
        v.ID_STORE,
        v.DATE_RANGE_START,
        v.DATE_RANGE_END,
        v.VISITOR_COUNTS,
        d.VISITORS_FROM_CBGS,
        v.MEDIAN_DWELL,
        v.DISTANCE_FROM_HOME,
        d.DISTANCE_FROM_CBGS,
        coalesce(d.NUM_HOME_GROUPS, 0) AS NUM_HOME_GROUPS,
        t.AVG_TMEAN,
        t.AVG_TMIN,
        t.AVG_TMAX,
        t.AVG_TMEAN_ANOM,
        t.AVG_TMIN_ANOM,
        t.AVG_TMAX_ANOM,
        t.NUM_TEMPERATURE_DAYS
    FROM visits v
    JOIN pois p
        USING (ID_STORE)
    LEFT JOIN cbg_distances d
        USING (DATE_RANGE_START, DATE_RANGE_END, ID_STORE)
    LEFT JOIN prism_t_weekly t
        ON p.CELL_ID = t.CELL_ID
        AND v.DATE_RANGE_START = t.DATE_RANGE_START
    """
    return con.sql(query).pl()


@cache
def load_weekly_poi_segregation(
    con: DuckDBPyConnection,
    segregation_fn=segregation.compute_segregation,
    income_group_col: IncomeGroupCol = "INCOME_QUARTILE",
) -> pl.DataFrame:
    group_query = f"""
    SELECT
        v.ID_STORE,
        v.DATE_RANGE_START,
        v.DATE_RANGE_END,
        bg.{income_group_col} AS INCOME_GROUP,
        SUM(v.VISITORS_FROM_CBG) AS VISITORS_FROM_CBGS
    FROM cbg_visits v
    JOIN cbgs bg
        ON v.HOME_GEOID = bg.GEOID
    WHERE
        v.VISITORS_FROM_CBG > 0
        AND bg.{income_group_col} IS NOT NULL
    GROUP BY
        v.ID_STORE,
        v.DATE_RANGE_START,
        v.DATE_RANGE_END,
        bg.{income_group_col}
    """
    index = [
        "ID_STORE",
        "DATE_RANGE_START",
        "DATE_RANGE_END",
    ]
    segregation_df = segregation_fn(
        con.sql(group_query).pl(lazy=True),
        index=index,
        group_col="INCOME_GROUP",
        count_col="VISITORS_FROM_CBGS",
    )
    return segregation_df


@cache
def load_static_poi_segregation(
    con: DuckDBPyConnection,
    segregation_fn=segregation.compute_segregation,
    income_group_col: IncomeGroupCol = "INCOME_QUARTILE",
) -> pl.DataFrame:
    group_query = f"""
    SELECT
        v.ID_STORE,
        bg.{income_group_col} AS INCOME_GROUP,
        SUM(v.VISITORS_FROM_CBG) AS VISITORS_FROM_CBGS
    FROM cbg_visits v
    JOIN cbgs bg
        ON v.HOME_GEOID = bg.GEOID
    WHERE
        v.VISITORS_FROM_CBG > 0
        AND bg.{income_group_col} IS NOT NULL
    GROUP BY
        v.ID_STORE,
        bg.{income_group_col}
    """
    index = [
        "ID_STORE",
    ]
    segregation_df = segregation_fn(
        con.sql(group_query).pl(lazy=True),
        index=index,
        group_col="INCOME_GROUP",
        count_col="VISITORS_FROM_CBGS",
    ).rename({"SEGREGATION": "SEGREGATION_STATIC"})
    return segregation_df


def agg_pois_weekly(
    pois_weekly: pl.DataFrame,
    by: str | list[str] = "ID_STORE",
    bonus_expr: list[pl.Expr] | None = None,
) -> pl.DataFrame:
    if bonus_expr is None:
        bonus_expr = []
    return pois_weekly.group_by(by).agg(
        pl.col("VISITOR_COUNTS").sum(),
        pl.col("VISITORS_FROM_CBGS").sum(),
        pl.col("MEDIAN_DWELL").mean(),
        pl.col("DISTANCE_FROM_HOME").mean(),
        pl.col("DISTANCE_FROM_CBGS").mean(),
        (
            (pl.col("DISTANCE_FROM_CBGS") * pl.col("VISITORS_FROM_CBGS")).sum()
            / pl.col("VISITORS_FROM_CBGS").sum()
        ).alias("W_DISTANCE_FROM_CBGS"),
        pl.col("SEGREGATION").mean(),
        pl.col("AVG_TMEAN").mean(),
        pl.col("AVG_TMIN").mean(),
        pl.col("AVG_TMAX").mean(),
        pl.col("AVG_TMEAN_ANOM").mean(),
        pl.col("AVG_TMIN_ANOM").mean(),
        pl.col("AVG_TMAX_ANOM").mean(),
        pl.col("NUM_TEMPERATURE_DAYS").sum(),
        pl.col("ID_STORE").n_unique().alias("NUM_POIS"),
        *bonus_expr,
    )


if __name__ == "__main__":
    from wpp import db

    with db.get_con() as con:
        pois = load_pois(con)

    print(
        pois.group_by("CATEGORY", "NAICS_TITLE")
        .agg(pl.len())
        .filter(pl.col("CATEGORY") == "Other")
    )
