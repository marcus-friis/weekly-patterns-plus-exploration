import datetime as dt
import shutil

import polars as pl

from wpp import data, db
from wpp.utils import project_root

ROOT = project_root()
DATA_DIR = ROOT / "data"

# Simple pattern for CBG / aggregation keys (digits or plain strings, no escapes)
PAIR_RE = r'"[^"]*"\s*:\s*-?\d+'

# Escape-aware pattern for brand names (handles \" and \uXXXX inside keys)
BRAND_PAIR_RE = r'"(?:[^"\\]|\\.)*"\s*:\s*-?\d+'
BRAND_KEY_RE = r'^"((?:[^"\\]|\\.)*)"'
BRAND_VAL_RE = r":\s*(-?\d+)$"


def parse_pairs(col: str, key_name: str, value_name: str) -> pl.Expr:
    """Parse a JSON-ish {"k": int, ...} string into List(Struct{key_name, value_name})."""
    return (
        pl.col(col)
        .str.extract_all(PAIR_RE)
        .list.eval(
            pl.struct(
                pl.element().str.extract(r'"([^"]*)"').alias(key_name),
                pl.element()
                .str.extract(r":\s*(-?\d+)")
                .cast(pl.Int64)
                .alias(value_name),
            )
        )
        .alias(col)
    )


def parse_brands(col: str) -> pl.Expr:
    return (
        pl.col(col)
        .str.extract_all(BRAND_PAIR_RE)
        .list.eval(
            pl.struct(
                pl.element()
                .str.extract(BRAND_KEY_RE)
                .str.replace_all(r"\\(.)", "${1}")  # unescape \" and \\
                .alias("brand"),
                pl.element().str.extract(BRAND_VAL_RE).cast(pl.Int64).alias("visits"),
            )
        )
        .alias(col)
    )


if __name__ == "__main__":
    data_path = DATA_DIR / "ny-weekly-patterns-plus"
    lf = data.load_weekly_patterns_plus_parquet(data_path)

    poi_cols = [
        "ID_STORE",
        "LOCATION_NAME",
        "BRAND",
        "NAICS_CODE",
        "TOP_CATEGORY",
        "SUB_CATEGORY",
        "MSA_CODE",
        "POI_CBG",
        "LONGITUDE",
        "LATITUDE",
        "STREET_ADDRESS",
        "CITY",
        "REGION",
        "ISO_COUNTRY_CODE",
        "OPEN_DATE",
        "CLOSE_DATE",
    ]
    fct_cols = [
        "ID_STORE",
        "DATE_RANGE_START",
        "DATE_RANGE_END",
        "VISITOR_COUNTS",
        "MEDIAN_DWELL",
        "DISTANCE_FROM_HOME",
        "VISITOR_HOME_CBGS",
        "VISITOR_HOME_AGGREGATION",
        "RELATED_SAME_DAY_BRAND",
    ]

    # msa_set = {35620, 33100, 40140}
    msa_set = {35620}

    filtered = (
        lf.filter(pl.col("MSA_CODE").is_in(msa_set))
        .filter(
            pl.col("DATE_RANGE_START").is_between(
                dt.date(2017, 1, 1), dt.date(2019, 12, 31)
            )
        )
        .with_columns(
            pl.col("VISITOR_HOME_CBGS")
            .str.extract_all(r"\d+\":")
            .list.len()
            .alias("VISITOR_NUM_HOMES"),
            pl.col("VISITOR_HOME_CBGS")
            .str.extract_all(r":\s*(-?\d+)")
            .list.eval(pl.element().str.extract(r"(-?\d+)").cast(pl.Int64))
            .list.sum()
            .alias("VISITOR_HOME_CBGS_SUM"),
        )
        .with_columns(pl.len().over("ID_STORE").alias("NUM_POI_WEEKS"))
        .with_columns(
            parse_pairs("VISITOR_HOME_CBGS", "cbg", "visitors"),
            parse_pairs("VISITOR_HOME_AGGREGATION", "ct", "visitors"),
            parse_brands("RELATED_SAME_DAY_BRAND"),
        )
    )

    output_path = DATA_DIR / "filtered-wpp"
    backup_path = output_path.with_name(output_path.name + "_backup")

    # If a previous output exists, move it to the backup location
    if output_path.exists():
        if backup_path.exists():
            shutil.rmtree(backup_path)  # replace any older backup
        shutil.move(str(output_path), str(backup_path))
        print(f"Moved existing output to {backup_path}")

    pois_path = output_path / "pois"
    fct_path = output_path / "visits"
    pois_path.mkdir(parents=True, exist_ok=True)
    fct_path.mkdir(parents=True, exist_ok=True)

    filtered.select(fct_cols).sink_parquet(
        pl.PartitionBy(
            fct_path,
            key="DATE_RANGE_START",
        )
    )

    filtered.select(poi_cols).unique().sink_parquet(
        pl.PartitionBy(
            pois_path,
            key="MSA_CODE",
        )
    )

    # Construct sql tables
    with db.get_con() as con:
        db.run_sql_dir(con)
