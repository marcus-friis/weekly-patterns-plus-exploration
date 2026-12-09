from typing import Literal, overload

import polars as pl
from duckdb import DuckDBPyConnection

from wpp.cache import cache


@cache
def load_prism_cells(
    con: DuckDBPyConnection,
) -> pl.DataFrame:
    query = """
    SELECT *
    FROM prism_cells
    """
    return con.sql(query).pl()


@overload
def load_prism_t_weekly(
    con: DuckDBPyConnection, *, lazy: Literal[False] = False
) -> pl.DataFrame: ...


@overload
def load_prism_t_weekly(
    con: DuckDBPyConnection, *, lazy: Literal[True]
) -> pl.LazyFrame: ...


@overload
def load_prism_t_weekly(
    con: DuckDBPyConnection, *, lazy: bool
) -> pl.DataFrame | pl.LazyFrame: ...


def load_prism_t_weekly(
    con: DuckDBPyConnection, *, lazy: bool = False
) -> pl.DataFrame | pl.LazyFrame:
    query = """
    SELECT *
    FROM prism_t_weekly
    """
    return con.sql(query).pl(lazy=lazy)
