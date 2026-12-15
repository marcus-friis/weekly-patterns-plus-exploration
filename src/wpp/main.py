import matplotlib.pyplot as plt
import numpy as np
import pandas as pd
import polars as pl
import pyfixest as pf
import seaborn as sns

from wpp import config, data, db
from wpp.plotting.common import make_grid

sns.set_theme(style="ticks")


def plot_model(
    model,
    x: str,
    x_ref: str,
    x_order: list[str],
    group: str | None = None,
    split: str | None = None,
):
    models = model.to_list() if hasattr(model, "to_list") else [model]
    frames = []

    for fit in models:
        df = fit.tidy().reset_index()
        df = df.rename(columns={"Coefficient": "term"})

        prefix = f"{x}::"
        df = df[df["term"].str.startswith(prefix)].copy()
        df["category"] = df["term"].str[len(prefix) :].str.split(":").str[0]

        if group is not None:
            df["group"] = df["term"].str.extract(
                rf":(?:C\()?{group}(?:\))?::(.+)$", expand=False
            )
        else:
            df["group"] = "All"

        sample = fit.model.sample_split
        df["split"] = str(sample.value) if sample is not None else "All"
        frames.append(df)

    df = pd.concat(frames, ignore_index=True)

    if group is not None and df["group"].notna().sum() == 0:  # pyright: ignore[reportGeneralTypeIssues]
        raise ValueError(f"No coefficients found for group '{group}'")

    references = df[["split", "group"]].drop_duplicates()
    references = references.assign(
        category=x_ref,
        Estimate=0.0,
        **{"2.5%": 0.0, "97.5%": 0.0},
    )
    df = pd.concat([df, references], ignore_index=True)

    splits = df["split"].unique()
    groups = df["group"].dropna().unique()

    fig, axes = make_grid(
        len(splits),
        ncols=3,
        size=(5, 4),
        sharex=True,
        sharey=True,
    )

    colors = sns.color_palette(n_colors=len(groups))

    for ax, split_value in zip(axes, splits):
        subset = df[df["split"] == split_value]

        for color, group_value in zip(colors, groups):
            d = subset[subset["group"] == group_value]
            d = d.set_index("category").reindex(x_order)  # pyright: ignore[reportAttributeAccessIssue]

            y = d["Estimate"].to_numpy(dtype=float)
            low = d["2.5%"].to_numpy(dtype=float)
            high = d["97.5%"].to_numpy(dtype=float)

            ax.errorbar(
                np.arange(len(x_order)),
                y,
                yerr=[y - low, high - y],
                marker="o",
                capsize=3,
                color=color,
                label=str(group_value),
            )

        ax.axhline(0, color="black", linewidth=0.8, linestyle="--")
        ax.set_title(f"{split}: {split_value}" if split else "")
        ax.set_xticks(range(len(x_order)), x_order, rotation=45)
        ax.set_xlabel(x)
        ax.set_ylabel("Coefficient (95% CI)")

    if group is not None:
        fig.legend(
            *axes[0].get_legend_handles_labels(),
            title=group,
            loc="outside upper center",
            ncol=len(groups),
        )

    return fig, axes


def load_poi_df() -> pl.DataFrame:
    with db.get_con() as con:
        pois = data.pois.load_pois(con)
        poi_visits = data.pois.load_weekly_poi_visits(con)
        poi_seg = data.pois.load_weekly_poi_segregation(con)

    df = (
        poi_visits.filter(pl.col("DISTANCE_FROM_CBGS").is_not_null())
        .join(pois.select("ID_STORE", "CATEGORY", "POI_INCOME_QUARTILE"), on="ID_STORE")
        .with_columns(
            pl.col("DATE_RANGE_START").dt.iso_year().alias("YEAR"),
            pl.col("DATE_RANGE_START").dt.week().alias("WEEK_OF_YEAR"),
            pl.col("DISTANCE_FROM_CBGS").alias("DISTANCE"),
            pl.col("ID_STORE").alias("UNIT_ID"),
            pl.col("VISITORS_FROM_CBGS").alias("WEIGHT"),
            pl.col("POI_INCOME_QUARTILE").alias("INCOME_QUARTILE"),
        )
        .with_columns(
            (pl.col("YEAR") * 100 + pl.col("WEEK_OF_YEAR")).alias("YEAR_WEEK"),
            pl.col("AVG_TMAX")
            .bin_intervals(breaks, labels=labels)
            .alias("AVG_TMAX_BIN"),
            pl.col("AVG_TMAX_ANOM")
            .bin_intervals(breaks_anom, labels=labels_anom)
            .alias("AVG_TMAX_ANOM_BIN"),
        )
        .join(poi_seg, on=["ID_STORE", "DATE_RANGE_START"])
    )
    df = data.transformations.add_season(df)
    return df


def load_cbg_df() -> pl.DataFrame:
    with db.get_con() as con:
        cbgs = data.cbgs.load_cbgs(con)
        cbg_visits = data.cbgs.load_weekly_cbg_visits(con)
        cbg_seg = data.cbgs.load_weekly_cbg_segregation(con)

    df = (
        cbg_visits.join(cbgs.select("GEOID", "INCOME_QUARTILE"), on="GEOID")
        .with_columns(
            pl.col("DATE_RANGE_START").dt.iso_year().alias("YEAR"),
            pl.col("DATE_RANGE_START").dt.week().alias("WEEK_OF_YEAR"),
            pl.col("DISTANCE_FROM_CBG").alias("DISTANCE"),
            pl.col("GEOID").alias("UNIT_ID"),
            pl.col("VISITOR_COUNTS").alias("WEIGHT"),
        )
        .with_columns(
            (pl.col("YEAR") * 100 + pl.col("WEEK_OF_YEAR")).alias("YEAR_WEEK"),
            pl.col("AVG_TMAX")
            .bin_intervals(breaks, labels=labels)
            .alias("AVG_TMAX_BIN"),
            pl.col("AVG_TMAX_ANOM")
            .bin_intervals(breaks_anom, labels=labels_anom)
            .alias("AVG_TMAX_ANOM_BIN"),
        )
        .join(cbg_seg, on=["GEOID", "DATE_RANGE_START"])
    )
    df = data.transformations.add_season(df)
    return df


if __name__ == "__main__":
    figure_path = config.FIGURE_PATH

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

    poi_df = load_poi_df()
    cbg_df = load_cbg_df()
    print("Data loaded!")

    runs = [
        {
            "eq": f"SEGREGATION ~ i(AVG_TMAX_BIN, ref='{base_bin}') | CATEGORY + YEAR + WEEK_OF_YEAR",
            "name": "poi-baseline-segregation",
            "data": poi_df,
            "x_order": labels,
            "split": None,
            "weights": "VISITORS_FROM_CBGS",
        },
        {
            "eq": f"SEGREGATION ~ i(AVG_TMAX_BIN, ref='{base_bin}') | CATEGORY + YEAR + WEEK_OF_YEAR",
            "name": "poi-categories-segregation",
            "data": poi_df,
            "x_order": labels,
            "split": "CATEGORY",
            "weights": "VISITORS_FROM_CBGS",
        },
    ]

    for r in runs:
        df_raw = r["data"]
        if "ID_STORE" in df_raw.columns:
            filters = config.POI_FILTERS
        elif "GEOID" in df_raw.columns:
            filters = config.CBG_FILTERS
        else:
            raise

        for name, f in filters.items():
            subfigure_path = figure_path / name / "models"
            subfigure_path.mkdir(exist_ok=True, parents=True)

            df = df_raw.filter(f)
            kw = {
                "data": df,
                "weights": r.get("weights"),
                "fsplit": r.get("split"),  # split or fsplit
                "vcov": {"CRV1": "YEAR_WEEK"},
            }

            m = pf.feols(  # pyright: ignore[reportCallIssue]
                r["eq"],
                **kw,
            )
            m.summary()

            # fig, axes = plot_model(
            #     m,
            #     x=r["x"],
            #     x_ref=r["x_ref"],
            #     x_order=r["x_order"],
            #     group=r["group"],
            #     split=r["split"],
            # )

            fig = pf.iplot(m)  # pyright: ignore[reportCallIssue]

            fig.suptitle(r["name"])

            fig.savefig(
                subfigure_path / f"{r.get('name', 'unnamed')}.png",
                dpi=300,
                bbox_inches="tight",
            )

    # runs = [
    #     {
    #         "name": "poi-baseline-segregation",
    #         "data": poi_df,
    #         "x": "AVG_TMAX_BIN",
    #         "y": "SEGREGATION",
    #         "x_ref": base_bin,
    #         "x_order": labels,
    #         "fe_unit": "ID_STORE",
    #         "group": None,
    #         "split": None,
    #         "weights": "VISITORS_FROM_CBGS",
    #     },
    #     {
    #         "name": "poi-categories-segregation",
    #         "data": poi_df,
    #         "x": "AVG_TMAX_BIN",
    #         "y": "SEGREGATION",
    #         "x_ref": base_bin,
    #         "x_order": labels,
    #         "fe_unit": "ID_STORE",
    #         "group": None,
    #         "split": "CATEGORY",
    #         "weights": "VISITORS_FROM_CBGS",
    #     },
    #     {
    #         "name": "poi-anom-categories-by-season-segregation",
    #         "data": poi_df,
    #         "x": "AVG_TMAX_ANOM_BIN",
    #         "y": "SEGREGATION",
    #         "x_ref": base_bin_anom,
    #         "x_order": labels_anom,
    #         "fe_unit": "ID_STORE",
    #         "group": "SEASON",
    #         "split": "CATEGORY",
    #         "weights": "VISITORS_FROM_CBGS",
    #     },
    #     {
    #         "name": "poi-baseline-log-distance",
    #         "data": poi_df,
    #         "x": "AVG_TMAX_BIN",
    #         "y": "log(DISTANCE_FROM_CBGS)",
    #         "x_ref": base_bin,
    #         "x_order": labels,
    #         "fe_unit": "ID_STORE",
    #         "group": None,
    #         "split": None,
    #         "weights": "VISITORS_FROM_CBGS",
    #     },
    #     {
    #         "name": "poi-baseline-log-distance-from-home",
    #         "data": poi_df,
    #         "x": "AVG_TMAX_BIN",
    #         "y": "log(DISTANCE_FROM_HOME)",
    #         "x_ref": base_bin,
    #         "x_order": labels,
    #         "fe_unit": "ID_STORE",
    #         "group": None,
    #         "split": None,
    #         "weights": "VISITORS_FROM_CBGS",
    #     },
    #     {
    #         "name": "poi-anom-segregation",
    #         "data": poi_df,
    #         "x": "AVG_TMAX_ANOM_BIN",
    #         "y": "SEGREGATION",
    #         "x_ref": base_bin_anom,
    #         "x_order": labels_anom,
    #         "fe_unit": "ID_STORE",
    #         "group": None,
    #         "split": "SEASON",
    #         "weights": "VISITORS_FROM_CBGS",
    #     },
    #     {
    #         "name": "poi-anom-log-distance",
    #         "data": poi_df,
    #         "x": "AVG_TMAX_ANOM_BIN",
    #         "y": "log(DISTANCE_FROM_CBGS)",
    #         "x_ref": base_bin_anom,
    #         "x_order": labels_anom,
    #         "fe_unit": "ID_STORE",
    #         "group": None,
    #         "split": "SEASON",
    #         "weights": "VISITORS_FROM_CBGS",
    #     },
    #     {
    #         "name": "poi-anom-log-distance-from-home",
    #         "data": poi_df,
    #         "x": "AVG_TMAX_ANOM_BIN",
    #         "y": "log(DISTANCE_FROM_HOME)",
    #         "x_ref": base_bin_anom,
    #         "x_order": labels_anom,
    #         "fe_unit": "ID_STORE",
    #         "group": None,
    #         "split": "SEASON",
    #         "weights": "VISITORS_FROM_CBGS",
    #     },
    #     {
    #         "name": "cbg-baseline-segregation",
    #         "data": cbg_df,
    #         "x": "AVG_TMAX_BIN",
    #         "y": "SEGREGATION",
    #         "x_ref": base_bin,
    #         "x_order": labels,
    #         "fe_unit": "GEOID",
    #         "group": None,
    #         "split": None,
    #         "weights": "VISITOR_COUNTS",
    #     },
    #     {
    #         "name": "cbg-baseline-log-distance",
    #         "data": cbg_df,
    #         "x": "AVG_TMAX_BIN",
    #         "y": "log(DISTANCE_FROM_CBG)",
    #         "x_ref": base_bin,
    #         "x_order": labels,
    #         "fe_unit": "GEOID",
    #         "group": None,
    #         "split": None,
    #         "weights": "VISITOR_COUNTS",
    #     },
    #     {
    #         "name": "cbg-anom-segregation",
    #         "data": cbg_df,
    #         "x": "AVG_TMAX_ANOM_BIN",
    #         "y": "SEGREGATION",
    #         "x_ref": base_bin_anom,
    #         "x_order": labels_anom,
    #         "fe_unit": "GEOID",
    #         "group": None,
    #         "split": "SEASON",
    #         "weights": "VISITOR_COUNTS",
    #     },
    #     {
    #         "name": "cbg-anom-log-distance",
    #         "data": cbg_df,
    #         "x": "AVG_TMAX_ANOM_BIN",
    #         "y": "log(DISTANCE_FROM_CBG)",
    #         "x_ref": base_bin_anom,
    #         "x_order": labels_anom,
    #         "fe_unit": "GEOID",
    #         "group": None,
    #         "split": "SEASON",
    #         "weights": "VISITOR_COUNTS",
    #     },
    # ]

    # for r in runs:
    #     if r.get("group") is None:
    #         eq = f"{r['y']} ~ i({r['x']}, ref='{r['x_ref']}') | {r['fe_unit']} + DATE_RANGE_START"
    #     else:
    #         eq = f"{r['y']} ~ i({r['x']}, C({r['group']}), ref='{r['x_ref']}') | {r['fe_unit']} + {r['group']}:DATE_RANGE_START"
    #
    #     df_raw = r["data"]
    #
    #     if "ID_STORE" in df_raw.columns:
    #         filters = config.POI_FILTERS
    #     elif "GEOID" in df_raw.columns:
    #         filters = config.CBG_FILTERS
    #     else:
    #         raise
    #
    #     for name, f in filters.items():
    #         subfigure_path = figure_path / name / "models"
    #         subfigure_path.mkdir(exist_ok=True, parents=True)
    #
    #         df = df_raw.filter(f)
    #         kw = {
    #             "data": df,
    #             "weights": r.get("weights"),
    #             "fsplit": r.get("split"),  # split or fsplit
    #             "vcov": {"CRV1": "YEAR_WEEK"},
    #         }
    #
    #         m = pf.feols(  # pyright: ignore[reportCallIssue]
    #             eq,
    #             **kw,
    #         )
    #
    #         fig, axes = plot_model(
    #             m,
    #             x=r["x"],
    #             x_ref=r["x_ref"],
    #             x_order=r["x_order"],
    #             group=r["group"],
    #             split=r["split"],
    #         )
    #
    #         fig.suptitle(r["name"])
    #
    #         fig.savefig(
    #             subfigure_path / f"{r.get('name', 'unnamed')}.png",
    #             dpi=300,
    #             bbox_inches="tight",
    #         )

    # Y = "log(DISTANCE)"
    # X = "AVG_TMAX_ANOM_BIN"
    # X_REF = base_bin_anom
    # FE_UNIT = "UNIT_ID"
    # GROUP: str | None = "INCOME_QUARTILE"
    # SPLIT: str | None = "SEASON"
    # WEIGHTS: str = "WEIGHT"
    # kw = {
    #     "data": df,
    #     "weights": WEIGHTS,
    #     "fsplit": SPLIT,  # split or fsplit
    #     "vcov": {"CRV1": "YEAR_WEEK"},
    # }
    #
    # if GROUP is None:
    #     m = pf.feols(  # pyright: ignore[reportCallIssue]
    #         # f"{Y} ~ i({X}, ref='{X_REF}') | {FE_UNIT} + WEEK_OF_YEAR + YEAR",
    #         f"{Y} ~ i({X}, ref='{X_REF}') | {FE_UNIT} + DATE_RANGE_START",
    #         **kw,
    #     )
    # else:
    #     m = pf.feols(  # pyright: ignore[reportCallIssue]
    #         # f"{Y} ~ i({X}, C({GROUP}), ref='{X_REF}') | {FE_UNIT} + {GROUP}:WEEK_OF_YEAR + {GROUP}:YEAR",
    #         f"{Y} ~ i({X}, C({GROUP}), ref='{X_REF}') | {FE_UNIT} + {GROUP}:DATE_RANGE_START",
    #         **kw,
    #     )
    #
    # m.summary()
    #
    # fig, axes = plot_model(
    #     m,
    #     x=X,
    #     x_ref=X_REF,
    #     x_order=labels_anom,
    #     group=GROUP,
    #     split=SPLIT,
    # )
    #
    # fig.savefig(figure_path / "model.png", dpi=300, bbox_inches="tight")
