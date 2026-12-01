from pathlib import Path

import polars as pl
from duckdb import DuckDBPyConnection

from wpp import segregation
from wpp.cache import cache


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
    WITH inbound AS (
        SELECT
            DATE_RANGE_START,
            DATE_RANGE_END,
            POI_GEOID AS GEOID,

            SUM(VISITOR_COUNTS) AS INBOUND_VISITOR_COUNTS,

            SUM(
                DISTANCE_FROM_CBG
                * VISITOR_COUNTS
                * DISTANCE_COVERAGE
            )
            / NULLIF(
                SUM(VISITOR_COUNTS * DISTANCE_COVERAGE),
                0
            ) AS INBOUND_DISTANCE,

            SUM(
                VISITOR_COUNTS * DISTANCE_COVERAGE
            )
            / NULLIF(
                SUM(VISITOR_COUNTS),
                0
            ) AS INBOUND_DISTANCE_COVERAGE,

            COUNT(DISTINCT HOME_GEOID)
                AS INBOUND_NUM_ORIGINS

        FROM weekly_od_flows

        GROUP BY
            DATE_RANGE_START,
            DATE_RANGE_END,
            POI_GEOID
    ),

    outbound AS (
        SELECT
            DATE_RANGE_START,
            DATE_RANGE_END,
            HOME_GEOID AS GEOID,

            SUM(VISITOR_COUNTS) AS OUTBOUND_VISITOR_COUNTS,

            SUM(
                DISTANCE_FROM_CBG
                * VISITOR_COUNTS
                * DISTANCE_COVERAGE
            )
            / NULLIF(
                SUM(VISITOR_COUNTS * DISTANCE_COVERAGE),
                0
            ) AS OUTBOUND_DISTANCE,

            SUM(
                VISITOR_COUNTS * DISTANCE_COVERAGE
            )
            / NULLIF(
                SUM(VISITOR_COUNTS),
                0
            ) AS OUTBOUND_DISTANCE_COVERAGE,

            COUNT(DISTINCT POI_GEOID)
                AS OUTBOUND_NUM_DESTINATIONS

        FROM weekly_od_flows

        GROUP BY
            DATE_RANGE_START,
            DATE_RANGE_END,
            HOME_GEOID
    )

    SELECT
        COALESCE(
            i.DATE_RANGE_START,
            o.DATE_RANGE_START
        ) AS DATE_RANGE_START,

        COALESCE(
            i.DATE_RANGE_END,
            o.DATE_RANGE_END
        ) AS DATE_RANGE_END,

        COALESCE(
            i.GEOID,
            o.GEOID
        ) AS GEOID,

        COALESCE(
            i.INBOUND_VISITOR_COUNTS,
            0
        ) AS INBOUND_VISITOR_COUNTS,

        i.INBOUND_DISTANCE,
        i.INBOUND_DISTANCE_COVERAGE,

        COALESCE(
            i.INBOUND_NUM_ORIGINS,
            0
        ) AS INBOUND_NUM_ORIGINS,

        COALESCE(
            o.OUTBOUND_VISITOR_COUNTS,
            0
        ) AS OUTBOUND_VISITOR_COUNTS,

        o.OUTBOUND_DISTANCE,
        o.OUTBOUND_DISTANCE_COVERAGE,

        COALESCE(
            o.OUTBOUND_NUM_DESTINATIONS,
            0
        ) AS OUTBOUND_NUM_DESTINATIONS

    FROM inbound i

    FULL OUTER JOIN outbound o
        ON i.DATE_RANGE_START = o.DATE_RANGE_START
        AND i.DATE_RANGE_END = o.DATE_RANGE_END
        AND i.GEOID = o.GEOID
    """

    return con.sql(query).pl()


@cache
def load_weekly_cbg_segregation(
    con: DuckDBPyConnection,
    segregation_fn=segregation.compute_segregation,
) -> pl.DataFrame:
    query = """
    WITH inbound AS (
        SELECT
            DATE_RANGE_START,
            DATE_RANGE_END,
            POI_GEOID AS GEOID,
            'INBOUND' AS DIRECTION,
            HOME_INCOME_GROUP AS INCOME_GROUP,
            SUM(VISITOR_COUNTS) AS VISITOR_COUNTS
        FROM weekly_od_flows
        WHERE HOME_INCOME_GROUP IS NOT NULL
        GROUP BY
            DATE_RANGE_START,
            DATE_RANGE_END,
            POI_GEOID,
            HOME_INCOME_GROUP
    ),

    outbound AS (
        SELECT
            DATE_RANGE_START,
            DATE_RANGE_END,
            HOME_GEOID AS GEOID,
            'OUTBOUND' AS DIRECTION,
            POI_INCOME_GROUP AS INCOME_GROUP,
            SUM(VISITOR_COUNTS) AS VISITOR_COUNTS
        FROM weekly_od_flows
        WHERE POI_INCOME_GROUP IS NOT NULL
        GROUP BY
            DATE_RANGE_START,
            DATE_RANGE_END,
            HOME_GEOID,
            POI_INCOME_GROUP
    )

    SELECT * FROM inbound

    UNION ALL

    SELECT * FROM outbound
    """

    grouped = con.sql(query).pl(lazy=True)

    result = segregation_fn(
        grouped,
        index=[
            "DATE_RANGE_START",
            "DATE_RANGE_END",
            "GEOID",
            "DIRECTION",
        ],
        group_col="INCOME_GROUP",
        count_col="VISITOR_COUNTS",
    )

    return result.pivot(
        on="DIRECTION",
        index=[
            "DATE_RANGE_START",
            "DATE_RANGE_END",
            "GEOID",
        ],
        values="SEGREGATION",
    ).rename(
        {
            "INBOUND": "INBOUND_SEGREGATION",
            "OUTBOUND": "OUTBOUND_SEGREGATION",
        },
        strict=False,
    )
