"""Market Analyzer entrypoint (multipage via st.navigation).

Run:  uv run streamlit run src/market_analyzer/app.py
"""

from __future__ import annotations

import streamlit as st

from market_analyzer import db
from market_analyzer.refresh import get_refresh_manager
from market_analyzer.ui.sidebar import render_sidebar
from market_analyzer.views import exchange_comparison, market_overview

st.set_page_config(page_title="Market Analyzer", page_icon="📊", layout="wide")

# Read from the database and trigger background refreshes: the exchange list, plus
# the tickers of the previously selected exchanges (so the page is ready on open).
_manager = get_refresh_manager(db.get_db())
_manager.maybe_refresh_exchanges()
_manager.prefetch_saved_tickers()

nav = st.navigation(
    [
        st.Page(
            exchange_comparison.render,
            title="Exchange Comparison",
            icon="⚖️",
            url_path="exchange-comparison",
            default=True,
        ),
        st.Page(
            market_overview.render,
            title="Market Overview",
            icon="🌐",
            url_path="market-overview",
        ),
    ]
)

render_sidebar()
nav.run()
