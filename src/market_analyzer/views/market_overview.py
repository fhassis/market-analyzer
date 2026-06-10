"""Page: Market Overview — next increment (placeholder)."""

from __future__ import annotations

import streamlit as st


def render() -> None:
    st.title("🌐 Market Overview")
    st.info(
        "Under construction (next increment): CoinMarketCap-style treemap "
        "(market cap x 24h change), top gainers/losers, total market cap and "
        "the Fear & Greed Index."
    )
