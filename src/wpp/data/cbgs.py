import polars as pl
from duckdb import DuckDBPyConnection

from wpp import segregation
from wpp.cache import cache
from wpp.data.pois import IncomeGroupCol


@cache
def load_cbgs_weekly(
    con: DuckDBPyConnection,
) -> pl.DataFrame:
    cbgs_dim = load_cbgs(con)
    cbg_visits = load_weekly_cbg_visits(con)
    cbg_segregation = load_weekly_cbg_segregation(con)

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


@cache
def load_cbgs(
    con: DuckDBPyConnection,
) -> pl.DataFrame:
    query = """
    SELECT
        GEOID,
        CBSAFP,
        CBSA_NAME,
        CBSA_NAME_FULL,
        CBSA_TYPE,
        MEDIAN_HH_INCOME,
        MEDIAN_HH_INCOME_MOE,
        INCOME_QUARTILE,
        INCOME_DECILE,
        GEOM,
        CENTROID
    FROM cbgs_cbsa
    """

    return con.sql(query).pl()


@cache
def load_weekly_cbg_visits(
    con: DuckDBPyConnection,
) -> pl.DataFrame:
    query = """
    SELECT
        DATE_RANGE_START,
        DATE_RANGE_END,
        HOME_GEOID AS GEOID,
        SUM(VISITOR_COUNTS) AS VISITOR_COUNTS,
        SUM(DISTANCE_FROM_CBG * VISITOR_COUNTS) / SUM(VISITOR_COUNTS) AS DISTANCE_FROM_CBG,
        COUNT(DISTINCT POI_GEOID) AS NUM_DESTINATIONS
    FROM weekly_od_flows
    GROUP BY
        DATE_RANGE_START,
        DATE_RANGE_END,
        HOME_GEOID
    """
    return con.sql(query).pl()


@cache
def load_weekly_cbg_segregation(
    con: DuckDBPyConnection,
    segregation_fn=segregation.compute_segregation,
    income_group_col: IncomeGroupCol = "INCOME_QUARTILE",
) -> pl.DataFrame:
    query = f"""
    SELECT
        DATE_RANGE_START,
        DATE_RANGE_END,
        HOME_GEOID AS GEOID,
        bg.{income_group_col} AS INCOME_GROUP,
        SUM(VISITOR_COUNTS) AS VISITOR_COUNTS
    FROM weekly_od_flows od
    JOIN cbgs bg ON od.POI_GEOID = bg.GEOID
    WHERE bg.{income_group_col} IS NOT NULL
    GROUP BY 1, 2, 3, 4
    """

    return segregation_fn(
        con.sql(query).pl(lazy=True),
        index=[
            "DATE_RANGE_START",
            "DATE_RANGE_END",
            "GEOID",
        ],
        group_col="INCOME_GROUP",
        count_col="VISITOR_COUNTS",
    )
