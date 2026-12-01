from pathlib import Path

import polars as pl
from duckdb import DuckDBPyConnection

from wpp import segregation
from wpp.cache import cache


def load_weekly_patterns_plus_parquet(dir_path: Path | str) -> pl.LazyFrame:
    """Lazily load Weekly Patterns Plus parquet shards into a single LazyFrame."""
    dir_path = Path(dir_path)

    lf = pl.scan_parquet(dir_path / "*.parquet")
    return lf


@cache
def load_pois(
    con: DuckDBPyConnection,
) -> pl.DataFrame:
    query = """
    SELECT
        c.CBSA_NAME,
        c.CBSA_NAME_FULL,
        p.*,
        nc.NAICS_TITLE,
        COALESCE(nc.CATEGORY, 'Other') AS CATEGORY
    FROM pois p
    JOIN cbsa c
        ON p.CBSAFP = c.CBSAFP
    LEFT JOIN naics_categories nc
        ON p.NAICS_CODE = nc.NAICS_CODE
    """

    return con.sql(query).pl()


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
def load_weekly_poi_visits(
    con: DuckDBPyConnection,
) -> pl.DataFrame:
    query = """
    SELECT
        v.ID_STORE,
        v.DATE_RANGE_START,
        v.DATE_RANGE_END,
        v.VISITOR_COUNTS,
        v.MEDIAN_DWELL,
        v.DISTANCE_FROM_HOME,
        t.AVG_TMEAN,
        t.AVG_TMIN,
        t.AVG_TMAX,
        t.AVG_TMEAN_ANOM,
        t.AVG_TMIN_ANOM,
        t.AVG_TMAX_ANOM,
        t.NUM_TEMPERATURE_DAYS
    FROM visits v
    LEFT JOIN pois p
        USING (ID_STORE)
    LEFT JOIN prism_t_weekly t
        ON p.CELL_ID = t.CELL_ID
        AND v.DATE_RANGE_START = t.DATE_RANGE_START
    """

    return con.sql(query).pl()


@cache
def load_weekly_poi_segregation(
    con: DuckDBPyConnection,
    segregation_fn=segregation.compute_segregation,
) -> pl.DataFrame:
    group_query = """
    SELECT
        v.ID_STORE,
        v.DATE_RANGE_START,
        v.DATE_RANGE_END,
        bg.INCOME_GROUP,
        SUM(v.VISITORS_FROM_CBG) AS VISITORS_FROM_CBGS
    FROM block_group_visits v
    JOIN block_groups bg
        ON v.HOME_GEOID = bg.GEOID
    WHERE
        v.VISITORS_FROM_CBG > 0
        AND bg.INCOME_GROUP IS NOT NULL
    GROUP BY
        v.ID_STORE,
        v.DATE_RANGE_START,
        v.DATE_RANGE_END,
        bg.INCOME_GROUP
    """

    summary_query = """
    SELECT
        ID_STORE,
        DATE_RANGE_START,
        DATE_RANGE_END,
        SUM(VISITORS_FROM_CBG) AS VISITORS_FROM_CBGS,
        SUM(DISTANCE_FROM_CBG * VISITORS_FROM_CBG)
        / NULLIF(
            SUM(VISITORS_FROM_CBG)
                FILTER (WHERE DISTANCE_FROM_CBG IS NOT NULL),
            0
        ) AS DISTANCE_FROM_CBGS,
        COUNT(DISTINCT HOME_GEOID) AS NUM_HOME_GROUPS
    FROM block_group_visits
    WHERE VISITORS_FROM_CBG > 0
    GROUP BY
        ID_STORE,
        DATE_RANGE_START,
        DATE_RANGE_END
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

    summary_df = con.sql(summary_query).pl()

    return summary_df.join(
        segregation_df,
        on=index,
        how="left",
    )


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


@cache
def load_weekly_od_flows(
    con: DuckDBPyConnection,
) -> pl.DataFrame:
    query = """
    SELECT
        DATE_RANGE_START,
        DATE_RANGE_END,
        HOME_GEOID,
        POI_GEOID,
        CBSAFP,
        HOME_INCOME_GROUP,
        POI_INCOME_GROUP,
        VISITOR_COUNTS,
        DISTANCE_FROM_CBG,
        DISTANCE_COVERAGE
    FROM weekly_od_flows
    """

    return con.sql(query).pl()
