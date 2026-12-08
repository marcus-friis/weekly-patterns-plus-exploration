import matplotlib.pyplot as plt
import numpy as np
import polars as pl
import seaborn as sns
from matplotlib.axes import Axes


def plot_model(
    m, labels: list[str], base_bin: str, ax: Axes, label=None, offset=0.0
) -> Axes:
    t = m.tidy()
    t.index = t.index.str.extract(r"^TBIN::(.+)$", expand=False)
    t = t[t.index.notna()]  # drop anything that isn't a TBIN coefficient
    t.loc[base_bin] = 0  # reference bin
    t = t.reindex(labels)  # correct order, gaps if bin is empty

    ax.axhline(0, color="grey", ls="--", lw=0.8)
    ax.errorbar(
        np.arange(len(labels)) + offset,
        t["Estimate"],
        yerr=[t["Estimate"] - t["2.5%"], t["97.5%"] - t["Estimate"]],
        fmt="o",
        ms=3,
        capsize=2,
        label=label,
    )
    ax.set_xticks(range(len(labels)), labels, rotation=45, fontsize=7)
    return ax


def plot_tbin_distribution(
    df: pl.DataFrame, labels: list[str], seasons: dict[str, set[int]]
):
    """Share of observations per TBIN, for all data and for each season.

    `seasons` maps a name to a set of months, e.g. {"Summer": {6, 7, 8}}.
    """
    subsets = {"All": df}
    for name, months in seasons.items():
        subsets[name] = df.filter(pl.col("DATE_RANGE_START").dt.month().is_in(months))

    rows = []
    for name, d in subsets.items():
        counts = (
            d.group_by("TBIN")
            .len()
            .with_columns(
                (pl.col("len") / pl.col("len").sum()).alias("SHARE"),
                pl.lit(name).alias("SAMPLE"),
            )
        )
        rows.append(counts)
    plot_df = pl.concat(rows).to_pandas()

    fig, ax = plt.subplots()
    sns.barplot(plot_df, x="TBIN", y="SHARE", hue="SAMPLE", order=labels, ax=ax)
    ax.set_xlabel("Temperature anomaly bin")
    ax.set_ylabel("Share of POI-weeks")
    ax.tick_params(axis="x", rotation=45, labelsize=7)
    ax.legend(frameon=False)
    return fig
