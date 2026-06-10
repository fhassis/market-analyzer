"""Data refresh orchestration.

- The exchange-list refresh runs in a **background thread** (it does not block the UI).
- An exchange's ticker fetch is **on demand** (triggered on form submit), cached in
  DuckDB so subsequent calls are instant.

The background thread uses a thread-local cursor over the same DuckDB instance and
never calls ``st.*`` functions.
"""

from __future__ import annotations

import threading
from datetime import datetime, timedelta, timezone

import duckdb

from market_analyzer import config, db
from market_analyzer.sources.coingecko import CoinGeckoClient

DATASET_EXCHANGES = "exchanges"


def _tickers_dataset(exchange_id: str) -> str:
    return f"tickers:{exchange_id}"


def _utcnow() -> datetime:
    return datetime.now(timezone.utc).replace(tzinfo=None)


def _is_stale(fetched_at: datetime | None, max_age: timedelta) -> bool:
    if fetched_at is None:
        return True
    return _utcnow() - fetched_at > max_age


class RefreshManager:
    """Singleton (via st.cache_resource) that coordinates refreshes."""

    def __init__(self, con: duckdb.DuckDBPyConnection) -> None:
        self._con = con
        self._lock = threading.Lock()
        self._running: set[str] = set()
        # Live pagination progress per exchange: id -> {"pages": k, "rows": n}.
        self._progress: dict[str, dict[str, int]] = {}

    # --- state -------------------------------------------------------------
    def is_running(self, dataset: str) -> bool:
        with self._lock:
            return dataset in self._running

    def _mark(self, dataset: str, running: bool) -> None:
        with self._lock:
            if running:
                self._running.add(dataset)
            else:
                self._running.discard(dataset)

    # --- exchanges (background) -------------------------------------------
    def maybe_refresh_exchanges(self) -> None:
        """Trigger an exchange-list refresh if it is empty/stale."""
        meta = db.get_refresh_meta(self._con, DATASET_EXCHANGES)
        last = meta["last_refresh"] if meta else None
        empty = db.exchange_count(self._con) == 0
        if (empty or _is_stale(last, config.EXCHANGES_MAX_AGE)) and not self.is_running(
            DATASET_EXCHANGES
        ):
            self._start_exchange_thread()

    def force_refresh_exchanges(self) -> None:
        if not self.is_running(DATASET_EXCHANGES):
            self._start_exchange_thread()

    def _start_exchange_thread(self) -> None:
        self._mark(DATASET_EXCHANGES, True)
        threading.Thread(target=self._refresh_exchanges, daemon=True).start()

    def _refresh_exchanges(self) -> None:
        cur = self._con.cursor()  # thread-local cursor over the same DB
        db.set_refresh_meta(cur, DATASET_EXCHANGES, status="running")
        try:
            with CoinGeckoClient() as client:
                rows = client.list_exchanges()
            n = db.upsert_exchanges(cur, rows)
            db.set_refresh_meta(
                cur, DATASET_EXCHANGES, status="ok", rows=n, last_refresh=_utcnow()
            )
        except Exception as exc:  # noqa: BLE001 — record the error in meta
            db.set_refresh_meta(
                cur, DATASET_EXCHANGES, status="error", error=str(exc)[:500]
            )
        finally:
            self._mark(DATASET_EXCHANGES, False)

    # --- tickers (on demand, background) ----------------------------------
    def tickers_stale(self, exchange_id: str, force: bool = False) -> bool:
        """Whether an exchange's tickers are missing/stale (need a fetch)."""
        if force:
            return True
        return _is_stale(
            db.tickers_fetched_at(self._con, exchange_id), config.TICKERS_MAX_AGE
        )

    def ensure_tickers_async(self, exchange_id: str, force: bool = False) -> None:
        """Kick a background ticker fetch if missing/stale and not already running.

        No-op if the data is fresh or a fetch for this exchange is already in flight.
        """
        if not force and not self.tickers_stale(exchange_id):
            return
        key = _tickers_dataset(exchange_id)
        with self._lock:
            if key in self._running:
                return
            self._running.add(key)
        threading.Thread(
            target=self._fetch_tickers, args=(exchange_id,), daemon=True
        ).start()

    def tickers_running(self, exchange_ids: list[str]) -> list[str]:
        """Subset of the given exchanges whose tickers are being fetched."""
        return [e for e in exchange_ids if self.is_running(_tickers_dataset(e))]

    def ticker_progress(self, exchange_id: str) -> dict[str, int] | None:
        """Live pagination progress for an in-flight fetch, or None."""
        with self._lock:
            p = self._progress.get(exchange_id)
            return dict(p) if p else None

    def prefetch_saved_tickers(self) -> None:
        """At startup, refresh in background the tickers of the saved selection."""
        for exchange_id in db.get_state(self._con, "selected_exchanges", []):
            self.ensure_tickers_async(exchange_id)

    def _fetch_tickers(self, exchange_id: str) -> None:
        cur = self._con.cursor()  # thread-local cursor over the same DB
        ds = _tickers_dataset(exchange_id)
        db.set_refresh_meta(cur, ds, status="running")

        def on_page(pages: int, rows: int) -> None:
            with self._lock:
                self._progress[exchange_id] = {"pages": pages, "rows": rows}

        try:
            with CoinGeckoClient() as client:
                rows = list(client.exchange_tickers(exchange_id, on_page=on_page))
            n = db.replace_tickers(cur, exchange_id, rows)
            db.set_refresh_meta(cur, ds, status="ok", rows=n, last_refresh=_utcnow())
        except Exception as exc:  # noqa: BLE001 — record the error in meta
            db.set_refresh_meta(cur, ds, status="error", error=str(exc)[:500])
        finally:
            with self._lock:
                self._progress.pop(exchange_id, None)
            self._mark(ds, False)


def get_refresh_manager(con: duckdb.DuckDBPyConnection) -> RefreshManager:
    """Singleton accessor for Streamlit."""
    import streamlit as st

    @st.cache_resource
    def _make() -> RefreshManager:
        return RefreshManager(con)

    return _make()
