from collections.abc import Sequence
from pathlib import Path

import matplotlib.pyplot as plt
import polars as pl
import pyfixest as pf

from wpp import plotting

MODEL_COLS = [
    "ID_STORE",
    "DATE_RANGE_START",
    "TBIN",
    "CELL_ID",
]

SEASONS: dict[str, set[int]] = {
    "Summer": {6, 7, 8},
    "Winter": {1, 2, 12},
}


def get_bins(exog: str) -> tuple[Sequence[float], list[str], str]:
    """Return breakpoints, labels, and reference bin for a temperature variable."""

    if exog.endswith("_ANOM"):
        breaks = [-4, -2, -1, 1, 2, 4]
        labels = [
            "<-4",
            "-4,-2",
            "-2,-1",
            "-1,1",
            "1,2",
            "2,4",
            "4+",
        ]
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


def fit_binned(
    df: pl.DataFrame,
    outcome: str,
    base_bin: str,
):
    model_data = (
        df.select(*MODEL_COLS, outcome)
        .drop_nulls()
        .with_columns(pl.col(outcome).cast(pl.Float64))
    )

    return pf.feols(  # pyright: ignore[reportCallIssue]
        (
            f"{outcome} ~ "
            f"C(TBIN, contr.treatment(base='{base_bin}')) "
            f"| ID_STORE + DATE_RANGE_START"
        ),
        data=model_data,
        vcov={"CRV1": "ID_STORE + CELL_ID"},
        lean=True,
    )


def fit_subgroup_models(
    binned: pl.DataFrame,
    outcome: str,
    base_bin: str,
) -> dict[str, object]:
    """Fit the full-sample, seasonal, and POI-income models."""

    models = {
        "All": fit_binned(binned, outcome, base_bin),
    }

    for season, months in SEASONS.items():
        subset = binned.filter(pl.col("DATE_RANGE_START").dt.month().is_in(months))
        models[season] = fit_binned(subset, outcome, base_bin)

    for quartile in (1, 4):
        subset = binned.filter(pl.col("POI_INCOME_QUARTILE") == quartile)
        models[f"Income Q{quartile}"] = fit_binned(
            subset,
            outcome,
            base_bin,
        )

    return models


def plot_model_comparison(
    models: dict[str, object],
    labels: list[str],
    base_bin: str,
    title: str,
    output_path: Path,
) -> None:
    fig, ax = plt.subplots()

    comparison_labels = [label for label in models if label != "All"]
    offsets = dict(
        zip(
            comparison_labels,
            [-0.24, -0.08, 0.08, 0.24],
        )
    )

    plotting.models.plot_model(
        models["All"],
        labels,
        base_bin,
        ax,
        label="All",
        offset=0,
    )

    for label in comparison_labels:
        plotting.models.plot_model(
            models[label],
            labels,
            base_bin,
            ax,
            label=label,
            offset=offsets[label],
        )

    ax.legend(frameon=False)
    ax.set_title(title)

    output_path.parent.mkdir(parents=True, exist_ok=True)
    fig.savefig(output_path, bbox_inches="tight")
    plt.close(fig)


def run_model(
    binned: pl.DataFrame,
    exog: str,
    outcome: str,
    labels: list[str],
    base_bin: str,
    model_path: Path,
) -> None:
    models = fit_subgroup_models(
        binned=binned,
        outcome=outcome,
        base_bin=base_bin,
    )

    plot_model_comparison(
        models=models,
        labels=labels,
        base_bin=base_bin,
        title=f"Fixed effect coef\n{outcome} ~ {exog} | POI + WEEK",
        output_path=model_path / f"{exog}--{outcome}.png",
    )


def run_poi_models(
    pois_weekly: pl.DataFrame,
    exogs: Sequence[str],
    outcomes: Sequence[str],
    output_path: Path,
) -> None:
    """Run all POI temperature-bin models."""

    output_path.mkdir(parents=True, exist_ok=True)

    for exog in exogs:
        breaks, labels, base_bin = get_bins(exog)

        binned = pois_weekly.with_columns(
            pl.col(exog).bin_intervals(breaks, labels=labels).alias("TBIN")
        )

        fig = plotting.models.plot_tbin_distribution(
            binned,
            labels,
            SEASONS,
        )
        fig.savefig(
            output_path / f"tbin-distribution-{exog}.png",
            bbox_inches="tight",
        )
        plt.close(fig)

        for outcome in outcomes:
            print(f"{exog} -> {outcome}")

            run_model(
                binned=binned,
                exog=exog,
                outcome=outcome,
                labels=labels,
                base_bin=base_bin,
                model_path=output_path / "models",
            )
