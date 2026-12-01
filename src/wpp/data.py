from pathlib import Path

import polars as pl
from duckdb import DuckDBPyConnection

from wpp.cache import cache


def load_weekly_patterns_plus_parquet(dir_path: Path | str) -> pl.LazyFrame:
    """Lazily load Weekly Patterns Plus parquet shards into a single LazyFrame."""
    dir_path = Path(dir_path)

    lf = pl.scan_parquet(dir_path / "*.parquet")
    return lf


def load_cbgs(con: DuckDBPyConnection) -> pl.DataFrame:
    return con.sql("""
    SELECT
        GEOID,
        CBSAFP,
        CBSA_NAME,
        MEDIAN_HH_INCOME,
        NTILE(4) OVER (
            PARTITION BY CBSAFP
            ORDER BY MEDIAN_HH_INCOME
        ) AS INCOME_GROUP,
        GEOM
    FROM block_groups_cbsa
    """).pl()


@cache
def load_pois(con: DuckDBPyConnection) -> pl.DataFrame:
    query = """
        WITH v AS (
            SELECT ID_STORE, SUM(VISITOR_COUNTS) AS TOTAL_VISITORS
            FROM visits
            GROUP BY ID_STORE
        )
        SELECT
            CBSA_NAME, p.*, v.TOTAL_VISITORS AS VISITORS,
            COALESCE(CATEGORY, 'Other') AS CATEGORY, SUB_CATEGORY AS NAICS_TITLE
        FROM pois p
        JOIN v ON p.ID_STORE = v.ID_STORE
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
def load_weekly_poi_visits(con: DuckDBPyConnection) -> pl.DataFrame:
    query = """
    WITH temperature_weekly AS (
        SELECT
            v.ID_STORE,
            v.DATE_RANGE_START,
            v.DATE_RANGE_END,
            AVG(t.TMEAN) AS AVG_TMEAN,
            AVG(t.TMIN) AS AVG_TMIN,
            AVG(t.TMAX) AS AVG_TMAX,
            AVG(t.TMEAN - t.TMEAN_NORM) AS AVG_TMEAN_ANOM,
            AVG(t.TMIN - t.TMIN_NORM) AS AVG_TMIN_ANOM,
            AVG(t.TMAX - t.TMAX_NORM) AS AVG_TMAX_ANOM,
            COUNT(t.DATE) AS NUM_TEMPERATURE_DAYS
        FROM visits v
        JOIN pois p
            ON v.ID_STORE = p.ID_STORE
        LEFT JOIN prism_t_daily t
            ON p.CELL_ID = t.CELL_ID
           AND t.DATE >= v.DATE_RANGE_START
           AND t.DATE <= v.DATE_RANGE_END
        GROUP BY
            v.ID_STORE,
            v.DATE_RANGE_START,
            v.DATE_RANGE_END
    )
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
    LEFT JOIN temperature_weekly t
        USING (ID_STORE, DATE_RANGE_START, DATE_RANGE_END)
    """
    return con.sql(query).pl()


@cache
def load_weekly_poi_segregation(con: DuckDBPyConnection) -> pl.DataFrame:
    query = """
    WITH bg AS (
        SELECT
            GEOID,
            CBSAFP,
            MEDIAN_HH_INCOME,
            NTILE(4) OVER (
                PARTITION BY CBSAFP
                ORDER BY MEDIAN_HH_INCOME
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
        SUM(v.DIST * v.VISITOR_COUNTS) / SUM(v.VISITOR_COUNTS) AS DISTANCE_FROM_CBGS,
        COUNT(DISTINCT v.HOME_GEOID) AS NUM_HOME_GROUPS
    FROM block_group_visits_enhanced v
    JOIN bg
        ON v.HOME_GEOID = bg.GEOID
    GROUP BY
        v.ID_STORE,
        v.DATE_RANGE_START,
        v.DATE_RANGE_END,
        bg.INCOME_GROUP
    """
    poi_group_visits_weekly = con.sql(query).pl()
    poi_summary_weekly = poi_group_visits_weekly.group_by(
        "ID_STORE", "DATE_RANGE_START"
    ).agg(
        (
            (pl.col("DISTANCE_FROM_CBGS") * pl.col("VISITORS_FROM_CBGS")).sum()
            / pl.col("VISITORS_FROM_CBGS").sum()
        ).alias("DISTANCE_FROM_CBGS"),
        pl.col("NUM_HOME_GROUPS").sum().alias("NUM_HOME_GROUPS"),
    )

    poi_segregation_weekly = (
        poi_group_visits_weekly.sort("INCOME_GROUP")
        .pivot(
            "INCOME_GROUP",
            index=["ID_STORE", "DATE_RANGE_START", "DATE_RANGE_END"],
            values="VISITORS_FROM_CBGS",
            column_naming="combine",
        )
        .fill_null(0)
        .with_columns(
            pl.sum_horizontal(pl.selectors.starts_with("VISITORS_FROM_CBGS_")).alias(
                "VISITORS_FROM_CBGS"
            )
        )
        .with_columns(
            (
                pl.selectors.starts_with("VISITORS_FROM_CBGS_").cast(pl.Float64)
                / pl.col("VISITORS_FROM_CBGS").replace(0, None)
            ).name.replace("VISITORS_FROM_CBGS_", "TAU_")
        )
        .with_columns(
            (
                (2 / 3)
                * pl.sum_horizontal((pl.selectors.starts_with("TAU_") - 0.25).abs())
            ).alias("SEGREGATION")
        )
        .filter(pl.col("VISITORS_FROM_CBGS") > 0)
        .join(poi_summary_weekly, on=["ID_STORE", "DATE_RANGE_START"], how="left")
    )
    return poi_segregation_weekly


@cache
def load_weekly_od_flows(con: DuckDBPyConnection) -> pl.DataFrame:
    od = con.sql("""
        WITH store_flows AS (
            -- Aggregate visits before joining to POIs
            SELECT
                DATE_RANGE_START, DATE_RANGE_END,
                HOME_GEOID,
                ID_STORE,
                SUM(VISITOR_COUNTS) AS VISITOR_COUNTS,
                SUM(DIST * VISITOR_COUNTS) / SUM(VISITOR_COUNTS) AS DISTANCE_FROM_CBGS
            FROM block_group_visits_enhanced
            GROUP BY DATE_RANGE_START, DATE_RANGE_END, HOME_GEOID, ID_STORE
        ),

        od AS (
            -- Aggregate store-level flows to CBG-level flows
            SELECT
                DATE_RANGE_START, DATE_RANGE_END,
                sf.HOME_GEOID, p.POI_GEOID,
                SUM(sf.VISITOR_COUNTS) AS VISITOR_COUNTS,
                SUM(DISTANCE_FROM_CBGS * VISITOR_COUNTS) / SUM(VISITOR_COUNTS) AS DISTANCE_FROM_CBGS
            FROM store_flows sf
            JOIN pois p ON sf.ID_STORE = p.ID_STORE
            GROUP BY DATE_RANGE_START, DATE_RANGE_END, sf.HOME_GEOID, p.POI_GEOID
        ),

        bg AS (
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
            DATE_RANGE_START, DATE_RANGE_END,
            od.HOME_GEOID AS HOME_GEOID,
            od.POI_GEOID AS POI_GEOID,
            bgh.INCOME_GROUP AS HOME_INCOME_GROUP,
            bgp.INCOME_GROUP AS POI_INCOME_GROUP,
            od.VISITOR_COUNTS,
            od.DISTANCE_FROM_CBGS
        FROM od
        JOIN bg bgh
            ON od.HOME_GEOID = bgh.GEOID
        JOIN bg bgp
            ON od.POI_GEOID = bgp.GEOID
        """).pl()
    return od


# @cache
# def load_static_poi_segregation(con: DuckDBPyConnection) -> pl.DataFrame:
#     query = """
#         WITH bg AS (
#             SELECT
#                 GEOID, CBSAFP, MEDIAN_HH_INCOME,
#                 NTILE(4) OVER (PARTITION BY CBSAFP ORDER BY MEDIAN_HH_INCOME ASC) AS INCOME_GROUP
#             FROM block_groups_cbsa
#             WHERE MEDIAN_HH_INCOME IS NOT NULL
#         )
#         SELECT
#             v.ID_STORE, INCOME_GROUP,
#             SUM(VISITOR_COUNTS) AS TOTAL_VISITORS,
#             COUNT(*) AS NUM_WEEKS,
#             COUNT(DISTINCT HOME_GEOID) AS NUM_HOME_GROUPS,
#             SUM(DIST * VISITOR_COUNTS) / SUM(VISITOR_COUNTS) AS DISTANCE_FROM_CBGS
#         FROM block_group_visits_enhanced v
#         JOIN bg ON v.HOME_GEOID = bg.GEOID
#         GROUP BY v.ID_STORE, INCOME_GROUP
#     """
#     poi_group_visits = con.sql(query).pl()
#     poi_summary = poi_group_visits.group_by("ID_STORE").agg(
#         (
#             (pl.col("DISTANCE_FROM_CBGS") * pl.col("TOTAL_VISITORS")).sum()
#             / pl.col("TOTAL_VISITORS").sum()
#         ).alias("DISTANCE_FROM_CBGS"),
#         pl.col("NUM_HOME_GROUPS").sum().alias("NUM_HOME_GROUPS"),
#     )
#     poi_visits = (
#         poi_group_visits.sort("INCOME_GROUP")
#         .pivot(
#             "INCOME_GROUP",
#             index="ID_STORE",
#             values=["TOTAL_VISITORS"],
#             column_naming="combine",
#         )
#         .fill_null(0)
#         .with_columns(
#             pl.sum_horizontal(pl.selectors.starts_with("TOTAL_VISITORS_")).alias(
#                 "TOTAL_VISITORS"
#             )
#         )
#         .with_columns(
#             (
#                 pl.selectors.starts_with("TOTAL_VISITORS_").cast(pl.Float64)
#                 / pl.col("TOTAL_VISITORS").replace({0: None})
#             ).name.replace("TOTAL_VISITORS_", "TAU_")
#         )
#         .with_columns(
#             (
#                 (2 / 3)
#                 * pl.sum_horizontal((pl.selectors.starts_with("TAU_") - (1 / 4)).abs())
#             ).alias("SEGREGATION")
#         )
#         .filter(pl.col("TOTAL_VISITORS") > 0)
#         .join(poi_summary, on="ID_STORE", how="left")
#     )
#     return poi_visits
#
#
# @cache
# def load_static_cbg_segregation(con: DuckDBPyConnection) -> pl.DataFrame:
#     query = """
#         WITH bg AS (
#             SELECT
#                 GEOID, CBSAFP, MEDIAN_HH_INCOME,
#                 NTILE(4) OVER (PARTITION BY CBSAFP ORDER BY MEDIAN_HH_INCOME ASC) AS INCOME_GROUP
#             FROM block_groups_cbsa
#             WHERE MEDIAN_HH_INCOME IS NOT NULL
#         )
#         SELECT
#             v.HOME_GEOID AS GEOID, INCOME_GROUP,
#             SUM(VISITOR_COUNTS) AS TOTAL_VISITORS,
#             SUM(DIST * VISITOR_COUNTS) / SUM(VISITOR_COUNTS) AS DISTANCE_FROM_CBGS
#         FROM block_group_visits_enhanced v
#         JOIN pois p ON v.ID_STORE = p.ID_STORE
#         JOIN bg ON p.POI_GEOID = bg.GEOID
#         GROUP BY 1, 2
#     """
#     cbg_group_visits = con.sql(query).pl()
#
#     cbg_summary = cbg_group_visits.group_by("GEOID").agg(
#         (
#             (pl.col("DISTANCE_FROM_CBGS") * pl.col("TOTAL_VISITORS")).sum()
#             / pl.col("TOTAL_VISITORS").sum()
#         ).alias("DISTANCE_FROM_CBGS"),
#     )
#     cbg_visits = (
#         cbg_group_visits.sort("INCOME_GROUP")
#         .pivot(
#             "INCOME_GROUP",
#             index="GEOID",
#             values=["TOTAL_VISITORS"],
#             column_naming="combine",
#         )
#         .fill_null(0)
#         .with_columns(
#             pl.sum_horizontal(pl.selectors.starts_with("TOTAL_VISITORS_")).alias(
#                 "TOTAL_VISITORS"
#             )
#         )
#         .with_columns(
#             (
#                 pl.selectors.starts_with("TOTAL_VISITORS_").cast(pl.Float64)
#                 / pl.col("TOTAL_VISITORS").replace({0: None})
#             ).name.replace("TOTAL_VISITORS_", "TAU_")
#         )
#         .with_columns(
#             (
#                 (2 / 3)
#                 * pl.sum_horizontal((pl.selectors.starts_with("TAU_") - (1 / 4)).abs())
#             ).alias("SEGREGATION")
#         )
#         .filter(pl.col("TOTAL_VISITORS") > 0)
#         .join(cbg_summary, on="GEOID", how="left")
#     )
#     return cbg_visits
#
#
# @cache
# def load_weekly_cbg_segregation(con: DuckDBPyConnection) -> pl.DataFrame:
#     query = """
#     WITH bg AS (
#         SELECT
#             GEOID,
#             CBSAFP,
#             MEDIAN_HH_INCOME,
#             NTILE(4) OVER (
#                 PARTITION BY CBSAFP
#                 ORDER BY MEDIAN_HH_INCOME
#             ) AS INCOME_GROUP
#         FROM block_groups_cbsa
#         WHERE MEDIAN_HH_INCOME IS NOT NULL
#     ),
#     cbg_group_visits_weekly AS (
#         SELECT
#             v.HOME_GEOID AS GEOID,
#             v.DATE_RANGE_START,
#             v.DATE_RANGE_END,
#             bg.INCOME_GROUP,
#             SUM(v.VISITOR_COUNTS) AS TOTAL_VISITORS,
#             SUM(v.DIST * v.VISITOR_COUNTS)
#                 / SUM(v.VISITOR_COUNTS) AS DISTANCE_FROM_CBGS,
#             COUNT(*) AS NUM_POIS
#         FROM block_group_visits_enhanced v
#         JOIN pois p
#             ON v.ID_STORE = p.ID_STORE
#         JOIN bg
#             ON p.POI_GEOID = bg.GEOID
#         GROUP BY
#             v.HOME_GEOID,
#             v.DATE_RANGE_START,
#             v.DATE_RANGE_END,
#             bg.INCOME_GROUP
#     )
#     SELECT *
#     FROM cbg_group_visits_weekly
#     ORDER BY
#         GEOID,
#         DATE_RANGE_START,
#         INCOME_GROUP
#     """
#     cbg_group_visits_weekly = con.sql(query).pl()
#
#     cbg_summary_weekly = cbg_group_visits_weekly.group_by(
#         "GEOID",
#         "DATE_RANGE_START",
#     ).agg(
#         (
#             (pl.col("DISTANCE_FROM_CBGS") * pl.col("TOTAL_VISITORS")).sum()
#             / pl.col("TOTAL_VISITORS").sum()
#         ).alias("DISTANCE_FROM_CBGS"),
#         pl.col("NUM_POIS").sum().alias("NUM_POIS"),
#     )
#
#     cbg_visits_weekly = (
#         cbg_group_visits_weekly.sort("INCOME_GROUP")
#         .pivot(
#             "INCOME_GROUP",
#             index=[
#                 "GEOID",
#                 "DATE_RANGE_START",
#                 "DATE_RANGE_END",
#             ],
#             column_naming="combine",
#         )
#         .fill_null(
#             0,
#             matches_supertype=False,
#         )
#         .with_columns(
#             pl.sum_horizontal(pl.selectors.starts_with("TOTAL_VISITORS_")).alias(
#                 "TOTAL_VISITORS"
#             )
#         )
#         .with_columns(
#             (
#                 pl.selectors.starts_with("TOTAL_VISITORS_").cast(pl.Float64)
#                 / pl.col("TOTAL_VISITORS").replace(0, None)
#             ).name.replace("TOTAL_VISITORS_", "TAU_")
#         )
#         .with_columns(
#             (
#                 (2 / 3)
#                 * pl.sum_horizontal((pl.selectors.starts_with("TAU_") - 0.25).abs())
#             ).alias("SEGREGATION")
#         )
#         .filter(pl.col("TOTAL_VISITORS") > 0)
#         .join(
#             cbg_summary_weekly,
#             on=["GEOID", "DATE_RANGE_START"],
#             how="left",
#         )
#     )
#
#     return cbg_visits_weekly
#
#
# if __name__ == "__main__":
#     from wpp import db
#
#     with db.get_con() as con:
#         df = load_weekly_poi_visits(con)
#     print(df)
