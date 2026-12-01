import polars as pl
from duckdb import DuckDBPyConnection

from wpp.cache import cache
from wpp.lol import segregation


@cache
def load_pois(con: DuckDBPyConnection) -> pl.DataFrame:
    query = """
        SELECT
            CBSA_NAME, p.*,
            COALESCE(CATEGORY, 'Other') AS CATEGORY, SUB_CATEGORY AS NAICS_TITLE
        FROM pois p
        JOIN cbsa c ON p.CBSAFP = c.CBSAFP
        LEFT JOIN NAICS_CATEGORIES nc ON p.NAICS_CODE = nc.NAICS_CODE
    """
    pois_dim = (
        con.sql(query)
        .pl()
        .with_columns(
            pl.col("CBSA_NAME").alias("CBSA_NAME_FULL"),
            pl.col("CBSA_NAME").str.extract(r"^([^-]*)", 1).alias("CBSA_NAME"),
        )
    )
    return pois_dim


@cache
def load_cbgs(
    con: DuckDBPyConnection,
) -> pl.DataFrame:
    query = """
    SELECT
        GEOID,
        CBSAFP,
        CBSA_NAME,
        MEDIAN_HH_INCOME,
        NTILE(4) OVER (
            PARTITION BY CBSAFP
            ORDER BY MEDIAN_HH_INCOME, GEOID
        ) AS INCOME_GROUP,
        GEOM
    FROM block_groups_cbsa
    WHERE MEDIAN_HH_INCOME IS NOT NULL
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
    query = """
    WITH income_groups AS (
        SELECT
            GEOID,
            NTILE(4) OVER (
                PARTITION BY CBSAFP
                ORDER BY MEDIAN_HH_INCOME, GEOID
            ) AS INCOME_GROUP
        FROM block_groups_cbsa
        WHERE MEDIAN_HH_INCOME IS NOT NULL
    )

    SELECT
        v.ID_STORE,
        v.DATE_RANGE_START,
        v.DATE_RANGE_END,
        bg.INCOME_GROUP,
        SUM(v.VISITOR_COUNTS) AS VISITORS_FROM_CBGS,

        SUM(
            CASE
                WHEN v.DIST IS NOT NULL
                    THEN v.DIST * v.VISITOR_COUNTS
            END
        )
        / NULLIF(
            SUM(
                CASE
                    WHEN v.DIST IS NOT NULL
                        THEN v.VISITOR_COUNTS
                    ELSE 0
                END
            ),
            0
        ) AS DISTANCE_FROM_CBGS,

        COUNT(DISTINCT v.HOME_GEOID) AS NUM_HOME_GROUPS

    FROM block_group_visits_enhanced v
    JOIN income_groups bg
      ON v.HOME_GEOID = bg.GEOID

    WHERE
        v.VISITOR_COUNTS > 0

    GROUP BY
        v.ID_STORE,
        v.DATE_RANGE_START,
        v.DATE_RANGE_END,
        bg.INCOME_GROUP
    """

    return segregation_fn(
        con.sql(query).pl(lazy=True),
        index=[
            "ID_STORE",
            "DATE_RANGE_START",
            "DATE_RANGE_END",
        ],
        group_col="INCOME_GROUP",
        count_col="VISITORS_FROM_CBGS",
    )


@cache
def load_weekly_cbg_visits(
    con: DuckDBPyConnection,
) -> pl.DataFrame:
    query = """
    WITH base AS (
        SELECT
            v.DATE_RANGE_START,
            v.DATE_RANGE_END,
            v.HOME_GEOID,
            p.POI_GEOID,
            v.VISITOR_COUNTS,
            v.DIST
        FROM block_group_visits_enhanced v
        JOIN pois p
          USING (ID_STORE)
        WHERE
            v.HOME_GEOID IS NOT NULL
            AND p.POI_GEOID IS NOT NULL
            AND v.VISITOR_COUNTS > 0
    ),

    inbound AS (
        SELECT
            DATE_RANGE_START,
            DATE_RANGE_END,
            POI_GEOID AS GEOID,

            SUM(VISITOR_COUNTS)
                AS INBOUND_VISITOR_COUNTS,

            SUM(
                CASE
                    WHEN DIST IS NOT NULL
                        THEN DIST * VISITOR_COUNTS
                END
            )
            / NULLIF(
                SUM(
                    CASE
                        WHEN DIST IS NOT NULL
                            THEN VISITOR_COUNTS
                        ELSE 0
                    END
                ),
                0
            ) AS INBOUND_DISTANCE,

            SUM(
                CASE
                    WHEN DIST IS NOT NULL
                        THEN VISITOR_COUNTS
                    ELSE 0
                END
            )::DOUBLE
            / NULLIF(SUM(VISITOR_COUNTS), 0)
                AS INBOUND_DISTANCE_COVERAGE,

            COUNT(DISTINCT HOME_GEOID)
                AS INBOUND_NUM_ORIGINS

        FROM base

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

            SUM(VISITOR_COUNTS)
                AS OUTBOUND_VISITOR_COUNTS,

            SUM(
                CASE
                    WHEN DIST IS NOT NULL
                        THEN DIST * VISITOR_COUNTS
                END
            )
            / NULLIF(
                SUM(
                    CASE
                        WHEN DIST IS NOT NULL
                            THEN VISITOR_COUNTS
                        ELSE 0
                    END
                ),
                0
            ) AS OUTBOUND_DISTANCE,

            SUM(
                CASE
                    WHEN DIST IS NOT NULL
                        THEN VISITOR_COUNTS
                    ELSE 0
                END
            )::DOUBLE
            / NULLIF(SUM(VISITOR_COUNTS), 0)
                AS OUTBOUND_DISTANCE_COVERAGE,

            COUNT(DISTINCT POI_GEOID)
                AS OUTBOUND_NUM_DESTINATIONS

        FROM base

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
    WITH income_groups AS (
        SELECT
            GEOID,
            NTILE(4) OVER (
                PARTITION BY CBSAFP
                ORDER BY MEDIAN_HH_INCOME, GEOID
            ) AS INCOME_GROUP
        FROM block_groups_cbsa
        WHERE MEDIAN_HH_INCOME IS NOT NULL
    ),

    base AS (
        SELECT
            v.DATE_RANGE_START,
            v.DATE_RANGE_END,
            v.HOME_GEOID,
            p.POI_GEOID,
            home.INCOME_GROUP
                AS HOME_INCOME_GROUP,
            destination.INCOME_GROUP
                AS POI_INCOME_GROUP,
            v.VISITOR_COUNTS

        FROM block_group_visits_enhanced v

        JOIN pois p
          ON v.ID_STORE = p.ID_STORE

        JOIN income_groups home
          ON v.HOME_GEOID = home.GEOID

        JOIN income_groups destination
          ON p.POI_GEOID = destination.GEOID

        WHERE
            v.VISITOR_COUNTS > 0
            AND v.HOME_GEOID IS NOT NULL
            AND p.POI_GEOID IS NOT NULL
    ),

    inbound AS (
        SELECT
            DATE_RANGE_START,
            DATE_RANGE_END,
            POI_GEOID AS GEOID,
            'INBOUND' AS DIRECTION,
            HOME_INCOME_GROUP AS INCOME_GROUP,
            SUM(VISITOR_COUNTS) AS VISITOR_COUNTS

        FROM base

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

        FROM base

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
    WITH income_groups AS (
        SELECT
            GEOID,
            NTILE(4) OVER (
                PARTITION BY CBSAFP
                ORDER BY MEDIAN_HH_INCOME, GEOID
            ) AS INCOME_GROUP
        FROM block_groups_cbsa
        WHERE MEDIAN_HH_INCOME IS NOT NULL
    ),

    od AS (
        SELECT
            v.DATE_RANGE_START,
            v.DATE_RANGE_END,
            v.HOME_GEOID,
            p.POI_GEOID,

            SUM(v.VISITOR_COUNTS)
                AS VISITOR_COUNTS,

            SUM(
                CASE
                    WHEN v.DIST IS NOT NULL
                        THEN v.DIST * v.VISITOR_COUNTS
                END
            )
            / NULLIF(
                SUM(
                    CASE
                        WHEN v.DIST IS NOT NULL
                            THEN v.VISITOR_COUNTS
                        ELSE 0
                    END
                ),
                0
            ) AS DISTANCE_FROM_CBGS,

            SUM(
                CASE
                    WHEN v.DIST IS NOT NULL
                        THEN v.VISITOR_COUNTS
                    ELSE 0
                END
            )::DOUBLE
            / NULLIF(
                SUM(v.VISITOR_COUNTS),
                0
            ) AS DISTANCE_COVERAGE

        FROM block_group_visits_enhanced v

        JOIN pois p
          USING (ID_STORE)

        WHERE
            v.VISITOR_COUNTS > 0
            AND v.HOME_GEOID IS NOT NULL
            AND p.POI_GEOID IS NOT NULL

        GROUP BY
            v.DATE_RANGE_START,
            v.DATE_RANGE_END,
            v.HOME_GEOID,
            p.POI_GEOID
    )

    SELECT
        od.*,
        home.INCOME_GROUP
            AS HOME_INCOME_GROUP,
        destination.INCOME_GROUP
            AS POI_INCOME_GROUP

    FROM od

    JOIN income_groups home
      ON od.HOME_GEOID = home.GEOID

    JOIN income_groups destination
      ON od.POI_GEOID = destination.GEOID
    """

    return con.sql(query).pl()
