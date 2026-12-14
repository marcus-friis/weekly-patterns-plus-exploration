import math

import matplotlib.pyplot as plt


def make_grid(n: int, ncols: int, size: tuple[float, float], **kwargs):
    """Constrained-layout grid with n visible axes; extras are hidden."""
    ncols = min(ncols, n)
    nrows = math.ceil(n / ncols)
    fig, axes = plt.subplots(
        nrows,
        ncols,
        layout="constrained",
        figsize=(size[0] * ncols, size[1] * nrows),
        squeeze=False,
        **kwargs,
    )
    axes = axes.flatten()
    for ax in axes[n:]:
        ax.set_visible(False)
    return fig, axes[:n]
