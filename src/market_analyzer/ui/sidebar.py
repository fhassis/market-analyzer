"""Sidebar: discreet last-update indicator + manual refresh button."""

from __future__ import annotations

import streamlit as st

from market_analyzer import db
from market_analyzer.refresh import DATASET_EXCHANGES, get_refresh_manager

_STATUS_ICON = {"ok": "🟢", "running": "🟡", "error": "🔴"}


def render_sidebar() -> None:
    con = db.get_db()
    manager = get_refresh_manager(con)

    with st.sidebar:
        st.caption("Data: CoinGecko (free tier)")
        _status_fragment(con, manager)


@st.fragment(run_every="5s")
def _status_fragment(con, manager) -> None:
    """Refreshes itself every 5s to reflect the end of the background refresh."""
    meta = db.get_refresh_meta(con, DATASET_EXCHANGES)
    running = manager.is_running(DATASET_EXCHANGES)

    if running or (meta and meta["status"] == "running"):
        status, label = "running", "updating…"
    elif meta:
        status, label = meta["status"], meta["status"]
    else:
        status, label = "running", "no data yet"

    icon = _STATUS_ICON.get(status, "⚪")
    last = meta["last_refresh"] if meta else None
    last_txt = last.strftime("%d/%m %H:%M UTC") if last else "—"

    st.caption(f"{icon} Exchanges: {label}")
    st.caption(f"Last update: {last_txt}")
    if meta and meta["status"] == "error" and meta.get("error"):
        st.caption(f"⚠️ {meta['error']}")

    if st.button("🔄 Refresh now", disabled=running, use_container_width=True):
        manager.force_refresh_exchanges()
        st.rerun()
