"""Coefficient plots for pyfixest models with one i() variable."""

import re
from collections.abc import Sequence

import pandas as pd
from lets_plot import (
    aes,
    element_text,
    geom_errorbar,
    geom_hline,
    geom_point,
    gggrid,
    ggplot,
    ggsize,
    ggtitle,
    labs,
    scale_x_discrete,
    theme,
)
from lets_plot.plot.core import PlotSpec
from lets_plot.plot.subplots import SupPlotsSpec
from pyfixest.estimation import Feols, FixestMulti


def _bin_key(label: str) -> tuple[float, int, str]:
    """Sort by the first number, with '<x' before 'x' and '>x' after."""
    number = re.search(r"-?\d+(\.\d+)?", label)
    value = float(number.group()) if number else float("inf")
    return value, label.startswith(">") - label.startswith("<"), label


def _levels(column: pd.Series) -> list[str]:
    """Bins in order: categorical order if set, else numeric order."""
    present = column.dropna()
    if isinstance(column.dtype, pd.CategoricalDtype):
        used = set(present)
        return [str(c) for c in column.cat.categories if c in used]
    return sorted(present.astype(str).unique(), key=_bin_key)


def plot_model(model: Feols) -> PlotSpec:
    """Plot the i() coefficients of one model with 95% CIs."""
    t = model.tidy()
    t = t[t.index.str.contains("::")]
    parts = t.index.str.split("::", n=1)
    variables = set(parts.str[0])
    if len(variables) != 1:
        raise ValueError(f"Expected one i() variable, found {sorted(variables)}.")
    var = variables.pop()
    t = t.assign(bin=parts.str[1])

    # pyfixest has no public accessor for the raw estimation data
    if getattr(model, "_data", None) is None:
        raise ValueError("Fit with store_data=True and lean=False.")
    levels = _levels(model._data[var])
    missing = [level for level in levels if level not in set(t["bin"])]
    if len(missing) != 1:
        raise ValueError(f"Expected one reference bin, found {missing}.")
    base_bin = missing[0]
    ref = pd.DataFrame({"bin": [base_bin], "Estimate": 0.0})
    df = pd.concat([t, ref], ignore_index=True)

    fixef = model.model.fixed_effects
    fit = model.fitstat
    stats = f"N = {model.sample_info.n_obs:,}, RMSE = {fit.rmse:.3f}, R² = {fit.r2:.3f}"
    if fixef:
        stats += f", within R² = {fit.r2_within:.3f}"

    title = f"FE: {' + '.join(fixef or ['none'])}"
    sample_split = model.model.sample_split
    if sample_split:
        title += f"\n{sample_split.var} = {sample_split.value}"

    return (  # pyright: ignore[reportReturnType]
        ggplot(df, aes(x="bin"))
        + geom_hline(yintercept=0, linetype="dashed", color="gray")
        + geom_errorbar(aes(ymin="2.5%", ymax="97.5%"), width=0.3)
        + geom_point(aes(y="Estimate"), size=3)
        + scale_x_discrete(limits=levels)
        + ggtitle(title, subtitle=stats)
        + labs(x=var, y=f"Effect vs. {base_bin}")
        + theme(
            axis_text_x=element_text(angle=45),
            plot_title=element_text(size=13),
            plot_subtitle=element_text(size=10),
        )
    )


def plot_models(models: Sequence[Feols], ncol: int = 3) -> SupPlotsSpec:
    """One subfigure per model; y-axis shared if the dep. var. is the same."""
    ncol = min(ncol, len(models))
    nrow = -(-len(models) // ncol)
    sharey = len({model.model.depvar for model in models}) == 1
    panels = [plot_model(model) for model in models]
    return gggrid(panels, ncol=ncol, sharey=sharey) + ggsize(420 * ncol, 360 * nrow)  # pyright: ignore[reportReturnType, reportArgumentType]


def plot_multi(m: FixestMulti, ncol: int = 3) -> SupPlotsSpec:
    """One subfigure per model in a FixestMulti."""
    return plot_models(list(m.all_fitted_models.values()), ncol)
