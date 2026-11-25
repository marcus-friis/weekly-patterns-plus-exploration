from itertools import product
from typing import Any

import matplotlib.pyplot as plt
import polars as pl
import pyfixest as pf
import seaborn as sns

from wpp import cache, correlations, data, db
from wpp.config import DB_PATH, PALETTE, ROOT
from wpp.plotting import analysis, descriptive

FIGURE_PATH = ROOT / "xxx-ny-2017-2019-figures"
DESCRIPTIVE_PATH = FIGURE_PATH / "descriptive"

sns.set_theme(style="ticks")
pl.Config.set_engine_affinity("streaming")


def agg_categories(df: pl.DataFrame, by: str | list[str]) -> pl.DataFrame:
    aggs = [
        pl.len().alias("NUM_POIS"),
        pl.col("SEGREGATION").mean(),
        (
            (pl.col("SEGREGATION") * pl.col("TOTAL_VISITORS")).sum()
            / pl.col("TOTAL_VISITORS").sum()
        ).alias("W_SEGREGATION"),
        pl.col("TOTAL_VISITORS").sum(),
        pl.col("TOTAL_VISITORS").mean().alias("AVG_VISITORS"),
        (
            (pl.col("DISTANCE_FROM_CBGS") * pl.col("TOTAL_VISITORS")).sum()
            / pl.col("TOTAL_VISITORS").sum()
        ).alias("DISTANCE_FROM_CBGS"),
    ]

    if "AVG_TMAX" in df.columns:
        aggs.append(pl.col("AVG_TMAX").mean())

    return df.group_by(by).agg(aggs)


if __name__ == "__main__":
    # load and prepare data
    with db.get_con(DB_PATH, read_only=True) as con:
        pois_dim = cache.cached_parquet(
            "pois",
            lambda: data.load_pois(con),
        )
        poi_visits = cache.cached_parquet(
            "static_poi_segregation",
            lambda: data.load_static_poi_segregation(con),
        ).with_columns(pl.col("TOTAL_VISITORS").cast(pl.Float64))
        pois = pois_dim.join(poi_visits, on="ID_STORE")
        categories = agg_categories(pois, ["CATEGORY", "NAICS_TITLE"])

        poi_visits_weekly = cache.cached_parquet(
            "weekly_poi_visits",
            lambda: data.load_weekly_poi_visits(con),
        )
        poi_segregation_weekly = cache.cached_parquet(
            "weekly_poi_segregation",
            lambda: data.load_weekly_poi_segregation(con),
        )

    pois_weekly = pois_dim.join(poi_visits_weekly, on="ID_STORE").join(
        poi_segregation_weekly,
        on=["ID_STORE", "DATE_RANGE_START", "DATE_RANGE_END"],
        how="left",
    )
    categories_weekly = agg_categories(pois_weekly, ["CATEGORY", "DATE_RANGE_START"])

    # FEATURES:
    # POI -> MSA, CBG, BRAND, CATEGORY, GEOM
    # VISITS -> VISITOR_COUNTS, MEDIAN_DWELL, DISTANCE_FROM_HOME, SEGREGATION, DISTANCE_FROM_CBGS
    # PRISM -> CELL, TMAX, TMEAN, TMIN, ANOM, (PRECIPITATION)

    # segregation
    # msas = pois.group_by("CBSA_NAME").agg(
    #     pl.col("SEGREGATION").mean().alias("AVG_SEGREGATION"),
    #     (
    #         (pl.col("SEGREGATION") * pl.col("TOTAL_VISITORS")).sum()
    #         / pl.col("TOTAL_VISITORS").sum()
    #     ).alias("W_AVG_SEGREGATION"),
    # )
    # print("Segregation by MSA")
    # print(msas.sort("CBSA_NAME"))

    # fig, ax = plt.subplots()
    # x = pois_weekly.filter(pl.col("DISTANCE_FROM_CBGS").is_not_null())
    # ax.scatter(x["DISTANCE_FROM_HOME"], x["DISTANCE_FROM_CBGS"], s=1, alpha=0.1)
    # fig.savefig("distvsdist.png")

    # correlations.print_segregation_summary(pois, categories, categories_weekly)
    #
    # # plots
    # analysis.plot_all(
    #     pois=pois,
    #     categories=categories,
    #     pois_weekly=pois_weekly,
    #     categories_weekly=categories_weekly,
    #     base_path=FIGURE_PATH,
    # )
    # descriptive.plot_all(
    #     pois=pois,
    #     pois_weekly=pois_weekly,
    #     base_path=DESCRIPTIVE_PATH,
    # )

    # weekly modeling
    # SEGREGATION, DISTANCE_FROM_CBGS
    OUTCOME = "DISTANCE_FROM_CBGS"
    # AVG_TMAX, AVG_TMAX_ANOM
    EXOG = "AVG_TMAX_ANOM"

    # naive_model = pf.feols(
    #     f"{OUTCOME} ~ {EXOG}",
    #     data=pois_weekly.select(OUTCOME, EXOG),
    # )
    # naive_model.summary()
    #
    # model = pf.feols(
    #     f"{OUTCOME} ~ {EXOG} | ID_STORE + DATE_RANGE_START",
    #     data=pois_weekly.select(
    #         "ID_STORE", "DATE_RANGE_START", OUTCOME, EXOG, "CELL_ID"
    #     ),
    #     vcov={"CRV1": "ID_STORE + CELL_ID"},
    # )
    # model.summary()

    # bins = [-float("inf"), 0, 5, 10, 15, 20, 25, 30, 35, float("inf")]
    # labels = ["<0", "0-5", "5-10", "10-15", "15-20", "20-25", "25-30", "30-35", "35+"]
    # base_bin = "20-25"

    bins = [-float("inf"), -4, -2, -1, 1, 2, 4, float("inf")]
    labels = ["<-4", "-4,-2", "-2,-1", "-1,1", "1,2", "2,4", "4+"]
    base_bin = "-1,1"

    pois_weekly = pois_weekly.with_columns(
        pl.col(EXOG).bin_intervals(bins[1:-1], labels=labels).alias("TBIN")
    )

    # bin exploration
    fig, ax = plt.subplots()
    bin_agg = pois_weekly.group_by("TBIN").agg(pl.len()).sort("TBIN")
    ax.bar(bin_agg["TBIN"], bin_agg["len"])
    fig.savefig("tbin.png")
    plt.close()

    def plot_model(m, ax, title=None):
        t = m.tidy()
        t.index = t.index.str.extract(r"\[T\.(.+)\]", expand=False)
        t.loc[base_bin] = 0  # reference bin
        t = t.reindex(labels)  # correct order, gaps if bin is empty
        ax.axhline(0, color="grey", ls="--", lw=0.8)
        ax.errorbar(
            labels,
            t["Estimate"],
            yerr=[t["Estimate"] - t["2.5%"], t["97.5%"] - t["Estimate"]],
            fmt="o-",
            ms=3,
            capsize=2,
        )
        ax.set_title(title, fontsize=8)
        ax.tick_params(axis="x", rotation=45, labelsize=7)

    model_bins = pf.feols(
        f"{OUTCOME} ~ C(TBIN, contr.treatment(base='{base_bin}')) | ID_STORE + DATE_RANGE_START",
        data=pois_weekly.select(
            "ID_STORE", "DATE_RANGE_START", OUTCOME, "TBIN", "CELL_ID"
        ),
        vcov={"CRV1": "ID_STORE + CELL_ID"},
    )
    model_bins.summary()

    # SUMMER
    months = {6, 7, 8}
    model_summer = pf.feols(
        f"{OUTCOME} ~ C(TBIN, contr.treatment(base='{base_bin}')) | ID_STORE + DATE_RANGE_START",
        data=pois_weekly.select(
            "ID_STORE", "DATE_RANGE_START", OUTCOME, "TBIN", "CELL_ID"
        ).filter(pl.col("DATE_RANGE_START").dt.month().is_in(months)),
        vcov={"CRV1": "ID_STORE + CELL_ID"},
    )
    model_summer.summary()

    # WINTER
    months = {6, 7, 8}
    model_winter = pf.feols(
        f"{OUTCOME} ~ C(TBIN, contr.treatment(base='{base_bin}')) | ID_STORE + DATE_RANGE_START",
        data=pois_weekly.select(
            "ID_STORE", "DATE_RANGE_START", OUTCOME, "TBIN", "CELL_ID"
        ).filter(pl.col("DATE_RANGE_START").dt.month().is_in(months)),
        vcov={"CRV1": "ID_STORE + CELL_ID"},
    )
    model_winter.summary()

    fig, ax = plt.subplots()
    plot_model(model_bins, ax)
    plot_model(model_summer, ax)
    plot_model(model_winter, ax)
    fig.savefig("qwerty.png")

    # # MSA x CATEGORY
    # cats = sorted(pois_weekly["CATEGORY"].unique().to_list())
    # msas = sorted(pois_weekly["CBSA_NAME"].unique().to_list())
    #
    # results: dict[tuple[str, str], tuple[Any, int]] = {}
    # combinations = product(cats + ["All"], msas + ["All"])
    # for pool in combinations:
    #     cat, msa = pool
    #     msa_expr = pl.col("CBSA_NAME") == msa if msa != "All" else pl.lit(True)
    #     cat_expr = pl.col("CATEGORY") == cat if cat != "All" else pl.lit(True)
    #     df = pois_weekly.filter(msa_expr, cat_expr).select(
    #         "ID_STORE", "DATE_RANGE_START", OUTCOME, "TBIN", "CELL_ID"
    #     )
    #     if df.height < 100:
    #         continue
    #
    #     model_p = pf.feols(
    #         f"{OUTCOME} ~ C(TBIN, contr.treatment(base='{base_bin}')) | ID_STORE + DATE_RANGE_START",
    #         data=df,
    #         vcov={"CRV1": "ID_STORE + CELL_ID"},
    #     )
    #     results[pool] = (model_p, df.height)
    #
    # def plot_model(m, ax, cat, title=None):
    #     t = m.tidy()
    #     t.index = t.index.str.extract(r"\[T\.(.+)\]", expand=False)
    #     t.loc[base_bin] = 0  # reference bin
    #     t = t.reindex(labels)  # correct order, gaps if bin is empty
    #     color = PALETTE.get(cat, "#4C78A8")
    #     ax.axhline(0, color="grey", ls="--", lw=0.8)
    #     ax.errorbar(
    #         labels,
    #         t["Estimate"],
    #         yerr=[t["Estimate"] - t["2.5%"], t["97.5%"] - t["Estimate"]],
    #         fmt="o-",
    #         ms=3,
    #         capsize=2,
    #         color=color,
    #     )
    #     ax.set_title(title, fontsize=8)
    #     ax.tick_params(axis="x", rotation=45, labelsize=7)
    #
    # # Individual plots
    # subfigure_path = FIGURE_PATH / "asdf"
    # subfigure_path.mkdir(parents=True, exist_ok=True)
    # for (cat, msa), (m, h) in results.items():
    #     fig, ax = plt.subplots(figsize=(5, 3.5))
    #     plot_model(m, ax, cat, f"{cat} | {msa} | n = ${h:,}$")
    #     fig.tight_layout()
    #     figure_path = subfigure_path / f"bins_{cat}_{msa}.png"
    #     fig.savefig(figure_path, dpi=200)
    #     plt.close(fig)
    #
    # # Grid: rows = category (+All), cols = CBSA (+All)
    # rows, cols = cats + ["All"], msas + ["All"]
    # fig, axes = plt.subplots(
    #     len(rows),
    #     len(cols),
    #     sharex=True,
    #     sharey=True,
    #     figsize=(2.5 * len(cols), 2.2 * len(rows)),
    #     squeeze=False,
    # )
    # for i, cat in enumerate(rows):
    #     for j, msa in enumerate(cols):
    #         ax = axes[i, j]
    #         if (cat, msa) in results:
    #             r = results[(cat, msa)]
    #             m, h = r
    #             plot_model(m, ax, cat, f"n = ${h:,}$")
    #         else:
    #             ax.set_axis_off()
    #         ax.set_ylim(-0.1, 0.1)
    #         ax.grid()
    #         sns.despine(ax=ax)
    #
    #         if i == len(rows) - 1:
    #             ax.set_xlabel(msa)
    #         if j == 0:
    #             ax.set_ylabel(cat)
    # fig.tight_layout()
    # figure_path = FIGURE_PATH / "grid.pdf"
    # fig.savefig(figure_path, format="pdf")
