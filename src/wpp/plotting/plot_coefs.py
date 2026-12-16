"""Coefficient plots for pyfixest event-bin regressions."""

from collections.abc import Sequence
from pathlib import Path

import pandas as pd
from lets_plot import (
    aes,
    element_text,
    facet_wrap,
    geom_errorbar,
    geom_hline,
    geom_point,
    ggplot,
    ggsave,
    ggsize,
    labs,
    scale_x_discrete,
    theme,
)
from lets_plot.plot.core import PlotSpec
from pyfixest.estimation import Feols, FixestMulti


def coef_table(
    m: Feols | FixestMulti, labels: Sequence[str], base_bin: str
) -> pd.DataFrame:
    """Collect estimates and 95% CIs, one panel per sample split."""
    models = list(m.all_fitted_models.values()) if isinstance(m, FixestMulti) else [m]
    tables: list[pd.DataFrame] = []
    for model in models:
        t = model.tidy().reset_index()
        t["bin"] = t["Coefficient"].str.split("::").str[-1]
        t = t[t["bin"].isin(labels)]
        t = t.rename(columns={"Estimate": "est", "2.5%": "lo", "97.5%": "hi"})
        # add the reference bin as an explicit zero
        ref = pd.DataFrame({"bin": [base_bin], "est": [0.0], "lo": [0.0], "hi": [0.0]})
        t = pd.concat([t[["bin", "est", "lo", "hi"]], ref], ignore_index=True)
        split_value = str(getattr(model, "_sample_split_value", None))
        t["panel"] = "All" if split_value.lower() in ("none", "all") else split_value
        tables.append(t)
    return pd.concat(tables, ignore_index=True)


def plot_coefs(df: pd.DataFrame, labels: Sequence[str], base_bin: str) -> PlotSpec:
    """Plot the output of `coef_table`."""
    n = df["panel"].nunique()
    ncol = min(n, 3)
    nrow = -(-n // ncol)
    p = (
        ggplot(df, aes(x="bin"))
        + geom_hline(yintercept=0, linetype="dashed", color="gray")
        + geom_errorbar(aes(ymin="lo", ymax="hi"), width=0.3)
        + geom_point(aes(y="est"), size=3)
        + scale_x_discrete(limits=list(labels))
        + labs(
            x="Daily max temperature bin (°C)",
            y=f"Effect on segregation vs. {base_bin} (95% CI)",
        )
        + theme(axis_text_x=element_text(angle=45))
        + ggsize(max(350 * ncol, 600), max(260 * nrow, 400))
    )
    if n > 1:
        p += facet_wrap("panel", ncol=ncol)
    return p


def save_coef_plot(
    m: Feols | FixestMulti, path: Path, labels: Sequence[str], base_bin: str
) -> None:
    """Plot a fitted model and save it, creating parent folders."""
    path.parent.mkdir(parents=True, exist_ok=True)
    fig = plot_coefs(coef_table(m, labels, base_bin), labels, base_bin)
    ggsave(fig, str(path.resolve()))
