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
        COUNTYFP,
        CBSAFP,
        CBSA_NAME,
        CBSA_NAME_FULL,
        CBSA_TYPE,
        POPULATION,
        POPULATION_MOE,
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
    WITH cbg_t_weekly AS (
        SELECT
            t.DATE_RANGE_START,
            t.DATE_RANGE_END,
            cpc.GEOID,
            SUM(cpc.BG_WEIGHT * t.AVG_TMAX)       AS AVG_TMAX,
            SUM(cpc.BG_WEIGHT * t.AVG_TMEAN)      AS AVG_TMEAN,
            SUM(cpc.BG_WEIGHT * t.AVG_TMIN)       AS AVG_TMIN,
            SUM(cpc.BG_WEIGHT * t.AVG_TMAX_ANOM)  AS AVG_TMAX_ANOM,
            SUM(cpc.BG_WEIGHT * t.AVG_TMEAN_ANOM) AS AVG_TMEAN_ANOM,
            SUM(cpc.BG_WEIGHT * t.AVG_TMIN_ANOM)  AS AVG_TMIN_ANOM,
            SUM(cpc.BG_WEIGHT)                    AS AREA_WEIGHT_SUM
        FROM cbg_prism_cells cpc
        JOIN prism_t_weekly t USING (CELL_ID)
        GROUP BY 1, 2, 3
    ),
    od_agg AS (
        SELECT
            DATE_RANGE_START,
            DATE_RANGE_END,
            HOME_GEOID AS GEOID,
            SUM(VISITOR_COUNTS) AS VISITOR_COUNTS,
            SUM(DISTANCE_FROM_CBG * VISITOR_COUNTS) / SUM(VISITOR_COUNTS) AS DISTANCE_FROM_CBG,
            COUNT(DISTINCT POI_GEOID) AS NUM_DESTINATIONS
        FROM weekly_od_flows
        GROUP BY 1, 2, 3
    )
    SELECT
        od.DATE_RANGE_START,
        od.DATE_RANGE_END,
        od.GEOID,
        od.VISITOR_COUNTS,
        od.DISTANCE_FROM_CBG,
        od.NUM_DESTINATIONS,
        t.AVG_TMAX,
        t.AVG_TMEAN,
        t.AVG_TMIN,
        t.AVG_TMAX_ANOM,
        t.AVG_TMEAN_ANOM,
        t.AVG_TMIN_ANOM,
        t.AREA_WEIGHT_SUM
    FROM od_agg od
    LEFT JOIN cbg_t_weekly t
        ON od.GEOID = t.GEOID
       AND od.DATE_RANGE_START = t.DATE_RANGE_START;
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


@cache
def load_static_cbg_segregation(
    con: DuckDBPyConnection,
    segregation_fn=segregation.compute_segregation,
    income_group_col: IncomeGroupCol = "INCOME_QUARTILE",
) -> pl.DataFrame:
    query = f"""
    SELECT
        od.HOME_GEOID AS GEOID,
        bg.{income_group_col} AS INCOME_GROUP,
        SUM(od.VISITOR_COUNTS) AS VISITOR_COUNTS
    FROM weekly_od_flows od
    JOIN cbgs bg ON od.POI_GEOID = bg.GEOID
    WHERE
        od.VISITOR_COUNTS > 0
        AND bg.{income_group_col} IS NOT NULL
    GROUP BY 1, 2
    """

    return segregation_fn(
        con.sql(query).pl(lazy=True),
        index=["GEOID"],
        group_col="INCOME_GROUP",
        count_col="VISITOR_COUNTS",
    ).rename({"SEGREGATION": "SEGREGATION_STATIC"})


def agg_cbgs_weekly(
    cbgs_weekly: pl.DataFrame,
    by: str | list[str] = "GEOID",
    bonus_expr: list[pl.Expr] | None = None,
) -> pl.DataFrame:
    if bonus_expr is None:
        bonus_expr = []
    return cbgs_weekly.group_by(by).agg(
        pl.col("VISITOR_COUNTS").sum(),
        pl.col("DISTANCE_FROM_CBG").mean(),
        (
            (pl.col("DISTANCE_FROM_CBG") * pl.col("VISITOR_COUNTS")).sum()
            / pl.col("VISITOR_COUNTS").sum()
        ).alias("W_DISTANCE_FROM_CBG"),
        pl.col("NUM_DESTINATIONS").mean(),
        pl.col("SEGREGATION").mean(),
        pl.col("AVG_TMEAN").mean(),
        pl.col("AVG_TMIN").mean(),
        pl.col("AVG_TMAX").mean(),
        pl.col("AVG_TMEAN_ANOM").mean(),
        pl.col("AVG_TMIN_ANOM").mean(),
        pl.col("AVG_TMAX_ANOM").mean(),
        pl.col("AREA_WEIGHT_SUM").mean(),
        pl.col("GEOID").n_unique().alias("NUM_CBGS"),
        *bonus_expr,
    )
