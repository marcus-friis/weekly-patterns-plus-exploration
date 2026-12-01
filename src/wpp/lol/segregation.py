import numpy as np
import polars as pl

N_GROUPS = 4


def compute_segregation(
    df: pl.DataFrame | pl.LazyFrame,
    index: list[str],
    group_col: str,
    count_col: str = "VISITOR_COUNTS",
    n_groups: int = N_GROUPS,
) -> pl.DataFrame:
    inv_n = 1 / n_groups
    norm = 1 / (2 * (1 - inv_n))
    n = pl.col("_n")

    return (
        df.lazy()
        .group_by(*index, group_col)
        .agg(pl.col(count_col).sum().cast(pl.Float64).alias("_n"))
        .filter(n > 0)
        .with_columns((n / n.sum().over(index)).alias("_tau"))
        .group_by(index)
        .agg(
            ((pl.col("_tau") - inv_n).abs().sum() + (n_groups - pl.len()) * inv_n)
            .mul(norm)
            .alias("SEGREGATION")
        )
        .collect()
    )


def compute_entropy_segregation(
    df: pl.DataFrame,
    index: list[str],
    group_col: str,
    count_col: str = "VISITOR_COUNTS",
    n_groups: int = N_GROUPS,
) -> pl.DataFrame:

    tau_cols = [f"TAU_{i}" for i in range(1, n_groups + 1)]

    return (
        df.pivot(
            group_col,
            index=index,
            values=count_col,
            aggregate_function="sum",
            column_naming="combine",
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
                pl.selectors.starts_with(f"{count_col}_") / pl.col("TOTAL_VISITORS")
            ).name.replace(f"{count_col}_", "TAU_")
        )
        .with_columns(
            (
                1
                - (
                    pl.sum_horizontal(
                        *[
                            (
                                -pl.col(c)
                                * pl.when(pl.col(c) > 0)
                                .then(pl.col(c).log())
                                .otherwise(0.0)
                            )
                            for c in tau_cols
                        ]
                    )
                    / np.log(n_groups)
                )
            ).alias("SEGREGATION")
        )
        .select(*index, "SEGREGATION")
    )
