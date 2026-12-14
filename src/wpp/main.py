import matplotlib.pyplot as plt
import numpy as np
import pandas as pd
import polars as pl
import pyfixest as pf
import seaborn as sns

from wpp import config, data, db

sns.set_theme(style="ticks")


type FilterType = pl.Expr | tuple[pl.Expr, ...]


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
            df["group"] = df["term"].str.extract(rf":{group}::(.+)$", expand=False)
        else:
            df["group"] = "All"

        sample = fit.model.sample_split
        df["split"] = str(sample.value) if sample is not None else "All"

        frames.append(df)

    df = pd.concat(frames, ignore_index=True)

    # Add reference category for each group and split
    references = df[["split", "group"]].drop_duplicates()
    references = references.assign(
        category=x_ref,
        Estimate=0.0,
        **{"2.5%": 0.0, "97.5%": 0.0},
    )
    df = pd.concat([df, references], ignore_index=True)

    splits = df["split"].unique()
    groups = df["group"].dropna().unique()

    fig, axes = plt.subplots(
        1,
        len(splits),
        figsize=(5 * len(splits), 4),
        sharey=True,
        squeeze=False,
    )
    axes = axes.ravel()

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

    axes[0].set_ylabel("Coefficient (95% CI)")

    if group is not None:
        fig.legend(
            *axes[0].get_legend_handles_labels(),
            title=group,
            loc="outside upper center",
            ncol=len(groups),
        )

    fig.tight_layout()
    return fig, axes


def load_poi_df(filter: FilterType | None = None) -> pl.DataFrame:
    with db.get_con() as con:
        pois = data.pois.load_pois(con)
        poi_visits = data.pois.load_weekly_poi_visits(con)
        poi_seg = data.pois.load_weekly_poi_segregation(con)

    if filter is None:
        filter = pl.lit(True)

    df = (
        poi_visits.filter(filter)
        .filter(pl.col("DISTANCE_FROM_CBGS").is_not_null())
        .join(pois.select("ID_STORE", "CATEGORY", "POI_INCOME_QUARTILE"), on="ID_STORE")
        .with_columns(
            pl.col("DATE_RANGE_START").dt.iso_year().alias("YEAR"),
            pl.col("DATE_RANGE_START").dt.week().alias("WEEK_OF_YEAR"),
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
    return pl.DataFrame()


if __name__ == "__main__":
    figure_path = config.FIGURE_PATH
    figure_path.mkdir(parents=True, exist_ok=True)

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

    poi_filter = (
        pl.col("NUM_HOME_GROUPS").fill_null(0).mean().over("ID_STORE") >= 20,
        pl.col("VISITORS_FROM_CBGS").mean().over("ID_STORE") >= 400,
    )
    df = load_poi_df(poi_filter)
    print("Data loaded!")

    Y = "log(DISTANCE_FROM_CBGS)"
    X = "AVG_TMAX_BIN"
    X_REF = base_bin
    GROUP: str | None = None
    SPLIT: str | None = "CATEGORY"
    kw = {
        "data": df,
        "weights": "VISITORS_FROM_CBGS",
        "vcov": {"CRV1": "YEAR_WEEK"},
        "fsplit": SPLIT,  # split or fsplit
    }

    if GROUP is None:
        m = pf.feols(  # pyright: ignore[reportCallIssue]
            f"{Y} ~ i({X}, ref='{X_REF}') | ID_STORE + WEEK_OF_YEAR + YEAR",
            **kw,
        )
    else:
        m = pf.feols(  # pyright: ignore[reportCallIssue]
            f"{Y} ~ i({X}, C({GROUP}), ref='{X_REF}') | ID_STORE + {GROUP}:WEEK_OF_YEAR + {GROUP}:YEAR",
            **kw,
        )

    m.summary()

    fig, axes = plot_model(
        m,
        x=X,
        x_ref=X_REF,
        x_order=labels,
        group=GROUP,
        split=SPLIT,
    )

    fig.savefig(figure_path / "model.png", dpi=300, bbox_inches="tight")
    plt.show()
