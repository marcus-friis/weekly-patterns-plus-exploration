import matplotlib.pyplot as plt
import polars as pl
import seaborn as sns

from wpp import config, data, db

sns.set_theme(style="ticks")

N_GROUPS = 4  # must match NTILE(n) in the loader


def compute_segregation(
    df: pl.DataFrame,
    index: list[str],
    group_col: str,
    count_col: str = "VISITOR_COUNTS",
    n_groups: int = N_GROUPS,
) -> pl.DataFrame:
    """S = sum_k |tau_k - 1/n| / (2 * (1 - 1/n)), in [0, 1]. (= 2/3 * sum for n=4)"""
    norm = 1 / (2 * (1 - 1 / n_groups))
    return (
        df.sort(group_col)
        .pivot(
            group_col,
            index=index,
            values=count_col,
            aggregate_function="sum",
            column_naming="combine",  # -> f"{count_col}_{g}"
        )
        .fill_null(0)
        .with_columns(
            pl.sum_horizontal(pl.selectors.starts_with(f"{count_col}_")).alias(
                "TOTAL_VISITORS"
            )
        )
        .filter(pl.col("TOTAL_VISITORS") > 0)
        .with_columns(
            (
                pl.selectors.starts_with(f"{count_col}_").cast(pl.Float64)
                / pl.col("TOTAL_VISITORS")
            ).name.replace(f"{count_col}_", "TAU_")
        )
        .with_columns(
            (
                norm
                * pl.sum_horizontal(
                    (pl.selectors.starts_with("TAU_") - 1 / n_groups).abs()
                )
            ).alias("SEGREGATION")
        )
    )


def weekly_origin_segregation(od_weekly: pl.DataFrame) -> pl.DataFrame:
    """For each home CBG and week: how are its residents' trips spread across
    destination income groups?"""
    seg = compute_segregation(
        od_weekly,
        index=["DATE_RANGE_START", "DATE_RANGE_END", "HOME_GEOID", "HOME_INCOME_GROUP"],
        group_col="POI_INCOME_GROUP",  # opposite side of the unit (HOME_GEOID)
    )

    summary = od_weekly.group_by("DATE_RANGE_START", "HOME_GEOID").agg(
        (
            (pl.col("DISTANCE_FROM_CBGS") * pl.col("VISITOR_COUNTS")).sum()
            / pl.col("VISITOR_COUNTS").sum()
        ).alias("DISTANCE_FROM_CBGS"),
        pl.col("POI_GEOID").n_unique().alias("NUM_POI_CBGS"),
    )
    return seg.join(summary, on=["DATE_RANGE_START", "HOME_GEOID"], how="left")


def weighted_mean(col: str, weight: str = "TOTAL_VISITORS") -> pl.Expr:
    return (pl.col(col) * pl.col(weight)).sum() / pl.col(weight).sum()


if __name__ == "__main__":
    with db.get_con() as con:
        od_weekly = data.load_weekly_od_flows(con)

    base_path = config.FIGURE_PATH / "origin-destination"
    base_path.mkdir(exist_ok=True, parents=True)

    seg = weekly_origin_segregation(od_weekly)

    # Tiny home CBGs inflate the index mechanically
    seg = seg.filter(pl.col("TOTAL_VISITORS") >= 5 * N_GROUPS)

    agg = (
        seg.group_by("DATE_RANGE_START", "HOME_INCOME_GROUP")
        .agg(
            pl.col("TOTAL_VISITORS").sum(),
            weighted_mean("DISTANCE_FROM_CBGS").alias("DISTANCE_FROM_CBGS"),
            weighted_mean("SEGREGATION").alias("SEGREGATION"),
        )
        .sort("HOME_INCOME_GROUP", "DATE_RANGE_START")
    )

    fig, (ax1, ax2) = plt.subplots(1, 2, figsize=(11, 4))
    for (income_group,), group in agg.group_by(
        "HOME_INCOME_GROUP", maintain_order=True
    ):
        label = f"Q{income_group}"
        ax1.plot(group["DATE_RANGE_START"], group["DISTANCE_FROM_CBGS"], label=label)
        ax2.plot(group["DATE_RANGE_START"], group["SEGREGATION"], label=label)

    ax1.set(title="Distance traveled", xlabel="Week", ylabel="Distance")
    ax2.set(
        title="Experienced segregation (origin)", xlabel="Week", ylabel="Segregation"
    )
    ax1.legend(title="Home income group")
    for ax in (ax1, ax2):
        ax.tick_params(axis="x", rotation=45)
    sns.despine()
    fig.tight_layout()
    fig.savefig(base_path / "origin-segregation.png", dpi=200)
