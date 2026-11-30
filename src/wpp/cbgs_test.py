from collections.abc import Sequence
from pathlib import Path

import matplotlib.pyplot as plt
import polars as pl
import pyfixest as pf
import seaborn as sns

from wpp import cache, data, db, plotting
from wpp.config import DB_PATH, FIGURE_PATH


def load_cbgs() -> pl.DataFrame:
    with db.get_con() as con:
        return con.sql("""
        SELECT
            GEOID,
            CBSAFP,
            CBSA_NAME,
            MEDIAN_HH_INCOME,
            NTILE(4) OVER (
                PARTITION BY CBSAFP
                ORDER BY MEDIAN_HH_INCOME
            ) AS INCOME_GROUP,
            GEOM
        FROM block_groups_cbsa
        """).pl()


if __name__ == "__main__":
    fig_path = FIGURE_PATH / "extra"
    fig_path.mkdir(exist_ok=True, parents=True)

    cbgs = load_cbgs()
    cbg_fig_path = fig_path / "msas"
    cbg_fig_path.mkdir(exist_ok=True, parents=True)
    for (cbsafp, cbsa_name), group in cbgs.group_by("CBSAFP", "CBSA_NAME"):
        print("plotting", cbsa_name)
        fig = plotting.extra.plot_cbg_boundaries(group)
        fig.get_axes()[0].set_title(cbsa_name)
        fig.savefig(cbg_fig_path / f"{cbsafp}.png")
