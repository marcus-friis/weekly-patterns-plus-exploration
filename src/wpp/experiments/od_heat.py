import matplotlib.pyplot as plt
import polars as pl
from duckdb import DuckDBPyConnection

from wpp import config, db


def load_od_heat(con: DuckDBPyConnection) -> pl.DataFrame:
    return con.sql("""
        WITH cbg_heat AS (
            select DATE_RANGE_START, CBSAFP, GEOID, SUM(BG_WEIGHT * AVG_TMAX) AS AVG_TMAX
            from block_group_prism_cells bgpc
            join block_groups bg using (geoid)
            join prism_t_weekly t using (cell_id)
            where cbsafp = '35620'
            group by 1, 2, 3
            HAVING SUM(BG_WEIGHT) > 0.99
        )
        SELECT
            bgv.DATE_RANGE_START, bgv.DATE_RANGE_END,
            p.ID_STORE, bgv.VISITORS_FROM_CBG, bgv.DISTANCE_FROM_CBG,
            pt.AVG_TMAX AS POI_AVG_TMAX,
            ht.AVG_TMAX AS HOME_AVG_TMAX
        FROM block_group_visits bgv
        JOIN pois p USING (ID_STORE)
        JOIN prism_t_weekly pt USING (CELL_ID, DATE_RANGE_START, DATE_RANGE_END)
        JOIN cbg_heat ht ON bgv.HOME_GEOID = ht.GEOID AND bgv.DATE_RANGE_START = ht.DATE_RANGE_START
    """).pl()


if __name__ == "__main__":
    with db.get_con() as con:
        df = load_od_heat(con)
    print(df)

    fig, ax = plt.subplots()
    ax.scatter(df["HOME_AVG_TMAX"], df["POI_AVG_TMAX"], s=1, alpha=0.01)
    fig.savefig(config.FIGURE_PATH / "lol.png")
