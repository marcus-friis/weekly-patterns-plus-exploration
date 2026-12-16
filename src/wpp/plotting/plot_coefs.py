"""Coefficient plots for pyfixest event-bin regressions."""

from collections.abc import Sequence
from pathlib import Path
from textwrap import fill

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


def _models(m: Feols | FixestMulti) -> list[Feols]:
    return list(m.all_fitted_models.values()) if isinstance(m, FixestMulti) else [m]


def _sample(model: Feols) -> str:
    value = str(getattr(model, "_sample_split_value", None))
    return "All" if value.lower() in ("none", "all") else value


def add_fit_info(p: PlotSpec, m: Feols | FixestMulti) -> PlotSpec:
    """Add the equation as subtitle and fit statistics as caption."""
    models = _models(m)
    first = models[0]
    fixef = (first._fixef or "none").replace("+", " + ")
    header = [
        f"Dep. var.: {first._depvar}",
        fill(f"Fixed effects: {fixef}", width=55, break_long_words=False),
    ]
    # header = [
    #     f"Dep. var.: {first._depvar}, Fixed effects: {first._fixef or 'none'}",
    # ]
    stats: list[str] = []
    for model in models:
        line = f"Obs.: {model._N}   RMSE: {model._rmse:.3f}   R2: {model._r2:.3f}"
        if model._fixef:
            line += f"   R2 Within: {model._r2_within:.3f}"
        if isinstance(m, FixestMulti):
            line = f"{_sample(model)}: {line}"
        stats.append(line)
    return p + labs(subtitle="\n".join(header), caption="\n".join(stats))


def coef_table(
    m: Feols | FixestMulti, labels: Sequence[str], base_bin: str
) -> pd.DataFrame:
    """Collect estimates and 95% CIs, one panel per sample split."""
    tables: list[pd.DataFrame] = []
    for model in _models(m):
        t = model.tidy().reset_index()
        t["bin"] = t["Coefficient"].str.split("::").str[-1]
        t = t[t["bin"].isin(labels)]
        t = t.rename(columns={"Estimate": "est", "2.5%": "lo", "97.5%": "hi"})
        # add the reference bin as an explicit zero
        ref = pd.DataFrame({"bin": [base_bin], "est": [0.0], "lo": [0.0], "hi": [0.0]})
        t = pd.concat([t[["bin", "est", "lo", "hi"]], ref], ignore_index=True)
        t["panel"] = _sample(model)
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
    m: Feols | FixestMulti,
    path: Path,
    labels: Sequence[str],
    base_bin: str,
) -> None:
    """Plot a fitted model and save it, creating parent folders."""
    path.parent.mkdir(parents=True, exist_ok=True)
    fig = plot_coefs(coef_table(m, labels, base_bin), labels, base_bin)
    ggsave(add_fit_info(fig, m), str(path.resolve()))
