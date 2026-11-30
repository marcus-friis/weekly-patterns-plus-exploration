import contextily as cx
from geopandas import gpd
import matplotlib as mpl
import matplotlib.pyplot as plt
import numpy as np
import polars as pl
import seaborn as sns
from matplotlib.figure import Figure
from matplotlib.patches import FancyArrowPatch


def plot_od_matrix(od_flows: pl.DataFrame) -> Figure:
    groups = [1, 2, 3, 4]

    # Aggregate and pivot in Polars
    matrix = (
        od_flows.group_by(["HOME_INCOME_GROUP", "POI_INCOME_GROUP"])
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
        title="Visitor Flows by Home and POI Income Groups",
        xlabel="POI Income Group (Quartile)",
        ylabel="Home Income Group (Quartile)",
    )

    fig.tight_layout()
    return fig


def plot_cbg_network(
    od_flows: pl.DataFrame,
    max_edges: int = 500,
    focus_fraction: float = 0.85,
) -> Figure:

    # Select strongest flows
    edges = (
        od_flows.filter(pl.col("HOME_GEOID") != pl.col("POI_GEOID"))
        .sort("VISITOR_COUNTS", descending=True)
        .head(max_edges)
    )

    # Extract unique CBGs
    nodes = pl.concat(
        [
            edges.select(
                pl.col("HOME_GEOID").alias("GEOID"),
                pl.col("HOME_INCOME_GROUP").alias("INCOME_GROUP"),
                pl.col("HOME_LON").alias("LON"),
                pl.col("HOME_LAT").alias("LAT"),
            ),
            edges.select(
                pl.col("POI_GEOID").alias("GEOID"),
                pl.col("POI_INCOME_GROUP").alias("INCOME_GROUP"),
                pl.col("POI_LON").alias("LON"),
                pl.col("POI_LAT").alias("LAT"),
            ),
        ]
    ).unique("GEOID")

    # Project coordinates to Web Mercator
    lon = nodes["LON"].to_numpy()
    lat = np.clip(nodes["LAT"].to_numpy(), -85, 85)

    x = 6378137 * np.radians(lon)
    y = 6378137 * np.log(np.tan(np.pi / 4 + np.radians(lat) / 2))

    positions = dict(zip(nodes["GEOID"], zip(x, y)))

    # Create figure
    fig, ax = plt.subplots(figsize=(14, 12))

    # Draw visitor flows
    counts = edges["VISITOR_COUNTS"].cast(pl.Float64).to_numpy()

    for edge, count in zip(edges.iter_rows(named=True), counts):
        arrow = FancyArrowPatch(
            positions[edge["HOME_GEOID"]],
            positions[edge["POI_GEOID"]],
            arrowstyle="-|>",
            mutation_scale=7,
            linewidth=0.3 + 2 * np.sqrt(count / counts.max()),
            color="grey",
            alpha=0.35,
            zorder=2,
        )
        ax.add_patch(arrow)

    # Draw CBGs
    scatter = ax.scatter(
        x,
        y,
        c=nodes["INCOME_GROUP"].to_numpy(),
        cmap="viridis",
        norm=mpl.colors.Normalize(1, 4),
        s=12,
        edgecolors="white",
        linewidths=0.3,
        zorder=3,
    )

    # Income quartile legend
    cbar = fig.colorbar(scatter, ax=ax, ticks=[1, 2, 3, 4])
    cbar.ax.set_yticklabels(["Q1 (Lowest)", "Q2", "Q3", "Q4 (Highest)"])
    cbar.set_label("Median household income quartile")

    # Zoom to main geographic cluster
    if not 0 < focus_fraction <= 1:
        raise ValueError("focus_fraction must be between 0 and 1.")

    tail = (1 - focus_fraction) / 2

    x_min, x_max = np.quantile(x, [tail, 1 - tail])
    y_min, y_max = np.quantile(y, [tail, 1 - tail])

    x_pad = max((x_max - x_min) * 0.05, 1000)
    y_pad = max((y_max - y_min) * 0.05, 1000)

    ax.set_xlim(x_min - x_pad, x_max + x_pad)
    ax.set_ylim(y_min - y_pad, y_max + y_pad)

    # Basemap and formatting
    cx.add_basemap(
        ax,
        # source=cx.providers.CartoDB.Positron,
        crs="EPSG:3857",
    )

    ax.set_title(f"CBG Visitor Flow Network (Top {edges.height} flows)")
    ax.set_axis_off()

    fig.tight_layout()
    return fig


def plot_cbg_boundaries(cbgs: pl.DataFrame) -> Figure:
    fig, ax = plt.subplots()

    attrs = cbgs.drop("GEOM").to_pandas()
    geom = gpd.GeoSeries.from_wkb(cbgs["GEOM"].to_list(), crs="EPSG:4326")
    gdf = gpd.GeoDataFrame(attrs, geometry=geom)

    gdf.boundary.plot(ax=ax)
    return fig
