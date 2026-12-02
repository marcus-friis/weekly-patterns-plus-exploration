import polars as pl
from duckdb import DuckDBPyConnection

from wpp import segregation
from wpp.cache import cache


@cache
def load_pois(
    con: DuckDBPyConnection,
) -> pl.DataFrame:
    query = """
    SELECT
        c.CBSA_NAME,
        c.CBSA_NAME_FULL,
        p.*,
        bg.INCOME_GROUP AS POI_INCOME_GROUP,
        nc.NAICS_TITLE,
        COALESCE(nc.CATEGORY, 'Other') AS CATEGORY
    FROM pois p
    JOIN cbsa c
        ON p.CBSAFP = c.CBSAFP
    JOIN block_groups bg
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
