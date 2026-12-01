import polars as pl
from duckdb import DuckDBPyConnection

from wpp.cache import cache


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
