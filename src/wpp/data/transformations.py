from collections.abc import Sequence

import polars as pl


def add_season(df):
    seasons = {
        12: "Winter",
        1: "Winter",
        2: "Winter",
        3: "Spring",
        4: "Spring",
        5: "Spring",
        6: "Summer",
        7: "Summer",
        8: "Summer",
        9: "Autumn",
        10: "Autumn",
        11: "Autumn",
    }
    return df.with_columns(
        pl.col("DATE_RANGE_START").dt.month().replace_strict(seasons).alias("SEASON")
    )


def get_bins(t_col: str) -> tuple[Sequence[float], list[str], str]:
    """Return (interior breakpoints, labels, base bin) for the exogenous variable."""
    if t_col.endswith("ANOM"):
        breaks = [-4, -2, -1, 1, 2, 4]
        labels = ["<-4", "-4,-2", "-2,-1", "-1,1", "1,2", "2,4", "4+"]
        base_bin = "-1,1"
    else:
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
    return breaks, labels, base_bin
