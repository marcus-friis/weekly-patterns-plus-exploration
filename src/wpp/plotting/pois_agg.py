import matplotlib.pyplot as plt
import polars as pl
import seaborn as sns
from adjustText import adjust_text
from matplotlib.lines import Line2D
from scipy.stats import spearmanr

from wpp.config import LABEL_CATEGORIES, PALETTE


def plot_categories(categories: pl.DataFrame):

    categories = categories.with_columns(
        pl.col("CATEGORY").replace_strict(PALETTE, default="#4C78A8").alias("COLOR"),
        pl.col("CATEGORY").str.replace_all("_", " ").alias("CATEGORY_LABEL"),
    )

    other = categories.filter(pl.col("CATEGORY") == "Other")
    main = categories.filter(pl.col("CATEGORY") != "Other")

    labels = main.filter(pl.col("CATEGORY").is_in(LABEL_CATEGORIES))

    legend_data = (
        main.select(
            "CATEGORY",
            "CATEGORY_LABEL",
            "COLOR",
        )
        .unique()
        .sort("CATEGORY")
    )

    other_pdf = other.to_pandas()
    main_pdf = main.to_pandas()

    fig, axes = plt.subplots(
        1,
        2,
        figsize=(16, 8),
        dpi=400,
        sharey=True,
        constrained_layout=True,
    )

    for ax, (x, title) in zip(
        axes,
        [
            ("VISITORS_FROM_CBGS", "Visitors vs segregation"),
            ("DISTANCE_FROM_CBGS", "Distance vs segregation"),
        ],
    ):
        if not other.is_empty():
            sns.scatterplot(
                data=other_pdf,
                x=x,
                y="SEGREGATION",
                size="NUM_POIS",
                sizes=(30, 350),
                color=PALETTE["Other"],
                alpha=0.20,
                linewidth=0,
                legend=False,
                zorder=1,
                ax=ax,
            )

        sns.scatterplot(
            data=main_pdf,
            x=x,
            y="SEGREGATION",
            hue="CATEGORY",
            size="NUM_POIS",
            sizes=(30, 350),
            palette=PALETTE,
            alpha=0.95,
            edgecolor="white",
            linewidth=1,
            legend=False,
            zorder=5,
            ax=ax,
        )

        corr_df = categories.select(
            pl.col(x).cast(pl.Float64).alias("x"),
            pl.col("SEGREGATION").cast(pl.Float64).alias("y"),
        ).drop_nulls()

        rho, p = spearmanr(
            corr_df["x"].to_numpy(),
            corr_df["y"].to_numpy(),
        )

        ax.text(
            0.03,
            0.97,
            f"ρ = {rho:.2f}\np = {p:.3g}\nn = {len(corr_df):,}",
            transform=ax.transAxes,
            ha="left",
            va="top",
            fontsize=10,
            bbox=dict(
                boxstyle="round",
                facecolor="white",
                edgecolor="none",
                alpha=0.8,
            ),
        )

        texts = [
            ax.text(
                row[x],
                row["SEGREGATION"],
                row["NAICS_TITLE"],
                fontsize=7,
                zorder=20,
            )
            for row in labels.select(
                x,
                "SEGREGATION",
                "NAICS_TITLE",
            ).iter_rows(named=True)
        ]

        adjust_text(
            texts,
            ax=ax,
            arrowprops={
                "arrowstyle": "-",
                "color": "0.3",
                "lw": 0.5,
                "alpha": 0.6,
            },
            expand=(1.15, 1.15),
        )

        ax.set(
            title=title,
            xscale="log",
            ylabel="Segregation",
        )

        ax.grid(alpha=0.15)

    handles = [
        Line2D(
            [0],
            [0],
            marker="o",
            linestyle="",
            markerfacecolor=row["COLOR"],
            markeredgecolor="white",
            markeredgewidth=0.75,
            markersize=8,
            label=row["CATEGORY_LABEL"],
        )
        for row in legend_data.iter_rows(named=True)
    ]

    fig.legend(
        handles=handles,
        title="Category",
        loc="center left",
        bbox_to_anchor=(1.02, 0.5),
        frameon=False,
    )

    sns.despine(fig=fig)

    return fig
