import polars as pl
from duckdb import DuckDBPyConnection

from wpp import segregation
from wpp.cache import cache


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
        INCOME_GROUP,
        GEOM,
        CENTROID
    FROM block_groups_cbsa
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
        SUM(
            DISTANCE_FROM_CBG
            * VISITOR_COUNTS
            * DISTANCE_COVERAGE
        )
        / NULLIF(
            SUM(VISITOR_COUNTS * DISTANCE_COVERAGE),
            0
        ) AS DISTANCE_FROM_CBG,
        SUM(
            VISITOR_COUNTS * DISTANCE_COVERAGE
        )
        / NULLIF(
            SUM(VISITOR_COUNTS),
            0
        ) AS DISTANCE_COVERAGE,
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
) -> pl.DataFrame:
    query = """
    SELECT
        DATE_RANGE_START,
        DATE_RANGE_END,
        HOME_GEOID AS GEOID,
        POI_INCOME_GROUP AS INCOME_GROUP,
        SUM(VISITOR_COUNTS) AS VISITOR_COUNTS
    FROM weekly_od_flows
    WHERE POI_INCOME_GROUP IS NOT NULL
    GROUP BY
        DATE_RANGE_START,
        DATE_RANGE_END,
        HOME_GEOID,
        POI_INCOME_GROUP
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
