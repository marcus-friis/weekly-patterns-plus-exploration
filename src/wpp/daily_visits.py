import polars as pl
import pyfixest as pf

from wpp import config, data, db
from wpp.plotting.plot_coefs import save_coef_plot

with db.get_con() as con:
    visits = con.sql("""
        select *
        from visits_daily
    """).pl()

    heat = con.sql("""
        select *
        from prism_t_daily
        where cell_id in (select distinct cell_id from pois)
    """).pl()

    pois = data.pois.load_pois(con)

df = (
    pois.select("ID_STORE", "POI_GEOID", "CATEGORY", "CELL_ID")
    .join(visits, on="ID_STORE")
    .join(heat, on=["DATE", "CELL_ID"])
)

breaks = [0, 5, 10, 15, 20, 25, 30, 35]
labels = [
    "<0",
    "0-5",
    "5-10",
    "10-15",
    "15-20",
    "20-25",
    "25-30",
    "30-35",
    "35+",
]
base_bin = "15-20"

breaks_anom = [-4, -2, -1, 1, 2, 4]
labels_anom = ["<-4", "-4,-2", "-2,-1", "-1,1", "1,2", "2,4", "4+"]
base_bin_anom = "-1,1"

df = df.with_columns(
    (pl.col("TMAX") - pl.col("TMAX_NORM")).alias("TMAX_ANOM")
).with_columns(
    pl.col("TMAX").bin_intervals(breaks, labels=labels).alias("TMAX_BIN"),
    pl.col("TMAX_ANOM")
    .bin_intervals(breaks_anom, labels=labels_anom)
    .alias("TMAX_ANOM_BIN"),
)

print("Data loaded")
print(df.height)

df = df.filter(
    pl.col("VISITS").mean().over("ID_STORE") >= 50,
    pl.len().over("ID_STORE") >= 52,
    pl.col("VISITS") > 0,
)

print("Data filtered")
print(df.height)

# print("fitting model")
#
# m = pf.feols(
#     "log(VISITS) ~ i(TMAX_BIN, ref='15-20') | DATE + ID_STORE",
#     data=df,
#     vcov={"CRV1": "DATE + CELL_ID"},
# )
#
# print("model fitted")
#
# m.summary()
#
# print("plotting")
# out = config.FIGURE_PATH / "daily-visits.png"
# save_coef_plot(m, out, labels, base_bin)

print("fitting category model")

m = pf.feols(
    "log(VISITS) ~ i(TMAX_BIN, ref='15-20') | DATE + ID_STORE",
    data=df.select("VISITS", "TMAX_BIN", "DATE", "ID_STORE", "CATEGORY", "CELL_ID"),
    vcov={"CRV1": "DATE + CELL_ID"},
    split="CATEGORY",
    lean=True,
    store_data=False,
    copy_data=False,
)

print("model fitted")

m.summary()

print("plotting")
out = config.FIGURE_PATH / "daily-category-visits.png"
save_coef_plot(m, out, labels, base_bin)
