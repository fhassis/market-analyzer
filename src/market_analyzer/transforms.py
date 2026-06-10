"""Pure transformations (Polars), Streamlit-free — easy to test."""

from __future__ import annotations

import polars as pl


def build_comparison(df: pl.DataFrame, coin: str | None = None) -> pl.DataFrame:
    """Pivot tickers into a pair x exchange table (value = USD volume).

    - ``df`` must have columns: ``exchange``, ``base``, ``target``, ``pair``,
      ``volume_usd``.
    - If ``coin`` is given, keep only pairs where the coin is base or target.
    - Cells without that pair on an exchange are ``null`` (pair not listed there).
    - Rows sorted by total liquidity (sum across exchanges), descending.
    """
    expected = {"exchange", "base", "target", "pair", "volume_usd"}
    if df.is_empty() or not expected.issubset(df.columns):
        return pl.DataFrame({"pair": []})

    if coin:
        c = coin.strip().upper()
        df = df.filter((pl.col("base") == c) | (pl.col("target") == c))

    if df.is_empty():
        return pl.DataFrame({"pair": []})

    pivot = df.pivot(
        values="volume_usd",
        index="pair",
        on="exchange",
        aggregate_function="sum",
    )

    exchange_cols = [c for c in pivot.columns if c != "pair"]
    # The pivot fills missing combos with 0; since real volume is > 0, we treat
    # 0 as "pair not listed on that exchange" -> null.
    pivot = pivot.with_columns(
        pl.when(pl.col(c) == 0).then(None).otherwise(pl.col(c)).alias(c)
        for c in exchange_cols
    )
    pivot = pivot.with_columns(
        _total=pl.sum_horizontal(pl.col(exchange_cols).fill_null(0))
    ).sort("_total", descending=True)
    return pivot.drop("_total")
