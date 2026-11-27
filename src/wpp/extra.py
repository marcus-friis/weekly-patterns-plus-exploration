import polars as pl

from wpp import cache, config, db, plotting


@cache.cache
def load_extra_data() -> pl.DataFrame:
    with db.get_con() as con:
        od_flows = con.sql("""
        WITH store_flows AS (
            -- Aggregate visits before joining to POIs
            SELECT
                HOME_GEOID,
                ID_STORE,
                SUM(VISITOR_COUNTS) AS VISITOR_COUNTS
            FROM block_group_visits
            GROUP BY HOME_GEOID, ID_STORE
        ),

        od AS (
            -- Aggregate store-level flows to CBG-level flows
            SELECT
                sf.HOME_GEOID,
                p.POI_GEOID,
                SUM(sf.VISITOR_COUNTS) AS VISITOR_COUNTS
            FROM store_flows sf
            JOIN pois p
                ON sf.ID_STORE = p.ID_STORE
            GROUP BY
                sf.HOME_GEOID,
                p.POI_GEOID
        ),

        bg AS (
            -- Calculate income quartiles and centroids once
            SELECT
                GEOID,
                NTILE(4) OVER (
                    PARTITION BY CBSAFP
                    ORDER BY MEDIAN_HH_INCOME, GEOID
                ) AS INCOME_GROUP,
                ST_X(CENTROID) AS LON,
                ST_Y(CENTROID) AS LAT
            FROM block_groups_cbsa
            WHERE MEDIAN_HH_INCOME IS NOT NULL
        )

        SELECT
            od.HOME_GEOID,
            od.POI_GEOID,
            bgh.INCOME_GROUP AS HOME_INCOME_GROUP,
            bgp.INCOME_GROUP AS POI_INCOME_GROUP,
            bgh.LON AS HOME_LON,
            bgh.LAT AS HOME_LAT,
            bgp.LON AS POI_LON,
            bgp.LAT AS POI_LAT,
            od.VISITOR_COUNTS
        FROM od
        JOIN bg bgh
            ON od.HOME_GEOID = bgh.GEOID
        JOIN bg bgp
            ON od.POI_GEOID = bgp.GEOID
        """).pl()

    return od_flows


if __name__ == "__main__":
    od_flows = load_extra_data()
    print(od_flows)
    base_path = config.FIGURE_PATH / "extra"
    base_path.mkdir(exist_ok=True)

    fig = plotting.extra.plot_od_matrix(od_flows)
    fig.savefig(base_path / "od-matrix.png")

    fig = plotting.extra.plot_cbg_network(od_flows)
    fig.savefig(base_path / "od-map.png")
