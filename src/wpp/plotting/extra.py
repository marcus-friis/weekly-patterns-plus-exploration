import matplotlib.pyplot as plt
import polars as pl
import seaborn as sns
from geopandas import gpd
from matplotlib.figure import Figure


def plot_od_matrix(od: pl.DataFrame) -> Figure:
    groups = od["HOME_INCOME_GROUP"].unique().sort().to_list()

    # Aggregate and pivot in Polars
    matrix = (
        od.group_by(["HOME_INCOME_GROUP", "POI_INCOME_GROUP"])
        .agg(pl.col("VISITOR_COUNTS").sum())
        .pivot(
            on="POI_INCOME_GROUP",
            index="HOME_INCOME_GROUP",
            values="VISITOR_COUNTS",
        )
        .sort("HOME_INCOME_GROUP")
    )

    # Ensure all income groups exist and are ordered
    matrix = (
        matrix.with_columns(
            [
                pl.col(str(g)).fill_null(0)
                if str(g) in matrix.columns
                else pl.lit(0).alias(str(g))
                for g in groups
            ]
        )
        .select(
            "HOME_INCOME_GROUP",
            *[str(g) for g in groups],
        )
        .with_columns(pl.col([str(g) for g in groups]).cast(pl.Float64))
    )

    # Convert only the numerical matrix to NumPy
    data = matrix.select([str(g) for g in groups]).to_numpy()

    fig, ax = plt.subplots(figsize=(8, 6))

    sns.heatmap(
        data,
        annot=True,
        fmt=",.0f",
        cmap="Blues",
        linewidths=0.5,
        xticklabels=["Q1 (Lowest)", "Q2", "Q3", "Q4 (Highest)"],
        yticklabels=["Q1 (Lowest)", "Q2", "Q3", "Q4 (Highest)"],
        cbar_kws={"label": "Visitor counts"},
        ax=ax,
    )

    ax.set(
        title="Visitor flows by origin and destination income groups",
        xlabel="Destination Income Group (Quartile)",
        ylabel="Origin Income Group (Quartile)",
    )

    fig.tight_layout()
    return fig


def plot_cbg_boundaries(cbgs: pl.DataFrame) -> Figure:
    fig, ax = plt.subplots(figsize=(12, 12))

    attrs = cbgs.drop("GEOM").to_pandas()
    geom = gpd.GeoSeries.from_wkb(cbgs["GEOM"].to_list(), crs="EPSG:4326")
    gdf = gpd.GeoDataFrame(attrs, geometry=geom)

    gdf.plot(
        column="INCOME_GROUP",
        ax=ax,
        legend=True,
        edgecolor="black",
        linewidth=0.2,
    )
    ax.set_axis_off()
    return fig
