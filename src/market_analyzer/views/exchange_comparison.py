"""Page: compare pair liquidity across exchanges."""

from __future__ import annotations

import streamlit as st

from market_analyzer import db
from market_analyzer.refresh import get_refresh_manager
from market_analyzer.transforms import build_comparison


def render() -> None:
    st.title("⚖️ Exchange Comparison")
    st.write(
        "Pick exchanges to compare each pair's liquidity (24h volume in USD). "
        "Rows = pair, columns = exchange; empty cell = pair not listed there."
    )

    con = db.get_db()
    manager = get_refresh_manager(con)
    exchanges = db.read_exchanges(con)

    if exchanges.is_empty():
        st.info("Loading the exchange list in the background… see status in the sidebar.")
        return

    id_to_name = dict(zip(exchanges["id"].to_list(), exchanges["name"].to_list()))

    # Seed the widget from the persisted selection on first load, keeping only
    # exchanges that still exist in the current list.
    if "ec_multiselect" not in st.session_state:
        saved = db.get_state(con, "selected_exchanges", [])
        st.session_state["ec_multiselect"] = [e for e in saved if e in id_to_name]

    selected = st.multiselect(
        "Exchanges",
        options=list(id_to_name.keys()),
        format_func=lambda i: id_to_name.get(i, i),
        key="ec_multiselect",
    )

    # The multiselect already triggered a rerun on change: persist the new value and
    # kick a background ticker fetch for anything missing/stale (no blocking).
    if selected != st.session_state.get("ec_persisted"):
        db.set_state(con, "selected_exchanges", selected)
        st.session_state["ec_persisted"] = selected
    for ex_id in selected:
        manager.ensure_tickers_async(ex_id)

    if not selected:
        st.caption("Add one or more exchanges above. The selection is saved automatically.")
        return

    coin = st.text_input(
        "Filter by coin (e.g. BTC, ETH, SOL)",
        help="Shows only pairs where the coin is base or target.",
    ).strip() or None

    # Auto-refresh only while fetches are in flight; otherwise render statically so
    # the user's column sorting is not reset every couple of seconds.
    if manager.tickers_running(selected):
        _live_results(con, manager, selected, id_to_name, coin)
    elif not _render_table(con, selected, coin):
        st.warning("No pairs found for this selection/filter.")


@st.fragment(run_every="2s")
def _live_results(con, manager, selected: list[str], id_to_name: dict, coin: str | None) -> None:
    """Poll every 2s while tickers are being fetched, filling the table as data lands."""
    pending = manager.tickers_running(selected)
    if not pending:
        st.rerun()  # done: full rerun renders the static table and stops polling
        return

    total = len(selected)
    done = total - len(pending)
    st.progress(done / total, text=f"Fetching tickers… {done}/{total} exchanges ready")
    # Live pagination detail per in-flight exchange (no total is known upfront).
    for ex_id in pending:
        name = id_to_name.get(ex_id, ex_id)
        p = manager.ticker_progress(ex_id)
        if p:
            st.caption(f"• {name}: {p['pages']} pages, {p['rows']} pairs…")
        else:
            st.caption(f"• {name}: starting…")
    _render_table(con, selected, coin)


def _render_table(con, selected: list[str], coin: str | None) -> bool:
    """Render the pivot table from the DB. Returns False if there is nothing to show."""
    table = build_comparison(db.read_tickers(con, selected), coin)
    if table.is_empty() or table.width <= 1:
        return False

    exchange_cols = [c for c in table.columns if c != "pair"]
    st.caption(
        f"{table.height} pairs • sorted by total liquidity (click a header to re-sort)"
    )
    st.dataframe(
        table,
        use_container_width=True,
        hide_index=True,
        column_config={
            "pair": st.column_config.TextColumn("Pair", pinned=True),
            **{
                col: st.column_config.NumberColumn(col, format="$ %.0f")
                for col in exchange_cols
            },
        },
    )
    return True
