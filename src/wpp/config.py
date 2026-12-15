import polars as pl

from wpp.utils import project_root

ROOT = project_root()
DB_PATH = ROOT / "wpp.duckdb"
FIGURE_PATH = ROOT / "2026-12-15-figures"

LABEL_CATEGORIES = {
    "Restaurants",
    "Grocery_Stores",
    "Public_Transportation",
    "Museums_Historical",
}

PALETTE = {
    "Other": "#D9D9D9",
    "Restaurants": "#D55E00",
    "Cafes_Coffee": "#E69F00",
    "Bars": "#8C2D62",
    "Grocery_Stores": "#009E73",
    "Specialty_Food": "#66C2A5",
    "Libraries": "#0072B2",
    "Museums_Historical": "#56B4E9",
    "Parks_Forests": "#228833",
    "Schools": "#AA4499",
    "Public_Transportation": "#C99400",
    "Retail": "#5F5F5F",
}


type FilterType = pl.Expr | tuple[pl.Expr, ...]

POI_FILTERS: dict[str, FilterType] = {
    "all": pl.lit(True),
    "moderate": (
        pl.col("NUM_HOME_GROUPS").fill_null(0).mean().over("ID_STORE") >= 10,
        pl.col("VISITORS_FROM_CBGS").mean().over("ID_STORE") >= 200,
    ),
    "strict": (
        pl.col("NUM_HOME_GROUPS").fill_null(0).mean().over("ID_STORE") >= 20,
        pl.col("VISITORS_FROM_CBGS").mean().over("ID_STORE") >= 400,
    ),
}

CBG_FILTERS: dict[str, FilterType] = {
    "all": pl.lit(True),
    "moderate": pl.col("VISITOR_COUNTS").mean().over("GEOID") >= 1000,
    "strict": pl.col("VISITOR_COUNTS").mean().over("GEOID") >= 10000,
}
