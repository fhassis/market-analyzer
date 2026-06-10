"""DuckDB persistence layer.

Pure functions (they take a connection) + a singleton accessor for Streamlit.
The background thread uses ``get_db().cursor()`` to get a thread-local cursor over
the same database instance; writes go through ``WRITE_LOCK``.
"""

from __future__ import annotations

import json
import threading
from contextlib import contextmanager
from datetime import datetime, timezone
from typing import Any, Iterator

import duckdb
import polars as pl

from market_analyzer import config

# Serialize writes coming from the refresh thread and the main Streamlit thread.
WRITE_LOCK = threading.Lock()

_SCHEMA = """
CREATE TABLE IF NOT EXISTS refresh_meta (
    dataset       TEXT PRIMARY KEY,
    last_refresh  TIMESTAMP,
    status        TEXT,
    rows          BIGINT,
    error         TEXT
);

CREATE TABLE IF NOT EXISTS exchanges (
    id           TEXT PRIMARY KEY,
    name         TEXT,
    trust_score  INTEGER,
    fetched_at   TIMESTAMP
);

CREATE TABLE IF NOT EXISTS exchange_tickers (
    exchange_id    TEXT,
    base           TEXT,
    target         TEXT,
    pair           TEXT,
    volume_usd     DOUBLE,
    trust_score    TEXT,
    last_traded_at TIMESTAMP,
    fetched_at     TIMESTAMP
);

CREATE TABLE IF NOT EXISTS app_state (
    key    TEXT PRIMARY KEY,
    value  TEXT
);
"""


def connect(path: str | None = None) -> duckdb.DuckDBPyConnection:
    """Open (creating file/dir if needed) and initialize the schema."""
    db_path = path or str(config.DB_PATH)
    if db_path != ":memory:":
        config.DATA_DIR.mkdir(parents=True, exist_ok=True)
    con = duckdb.connect(db_path)
    init_schema(con)
    return con


def init_schema(con: duckdb.DuckDBPyConnection) -> None:
    con.execute(_SCHEMA)


def get_db() -> duckdb.DuckDBPyConnection:
    """Singleton connection shared across Streamlit reruns."""
    import streamlit as st

    @st.cache_resource
    def _open() -> duckdb.DuckDBPyConnection:
        return connect()

    return _open()


def _now() -> datetime:
    # Naive UTC: DuckDB TIMESTAMP returns tz-naive datetimes; keeping ours naive
    # avoids errors when comparing data ages.
    return datetime.now(timezone.utc).replace(tzinfo=None)


@contextmanager
def _transaction(con: duckdb.DuckDBPyConnection) -> Iterator[None]:
    """Atomic write: readers see old data until COMMIT; rolls back on failure
    (so an interrupted DELETE+INSERT never leaves a table empty)."""
    con.execute("BEGIN TRANSACTION")
    try:
        yield
        con.execute("COMMIT")
    except Exception:
        con.execute("ROLLBACK")
        raise


# --- Writes ----------------------------------------------------------------
def upsert_exchanges(con: duckdb.DuckDBPyConnection, rows: list[dict[str, Any]]) -> int:
    """Fully replace the exchange list."""
    df = pl.DataFrame(
        rows,
        schema={"id": pl.Utf8, "name": pl.Utf8, "trust_score": pl.Int32},
    ).with_columns(fetched_at=pl.lit(_now()))
    with WRITE_LOCK, _transaction(con):
        con.execute("DELETE FROM exchanges")
        con.execute("INSERT INTO exchanges SELECT id, name, trust_score, fetched_at FROM df")
    return df.height


def replace_tickers(
    con: duckdb.DuckDBPyConnection, exchange_id: str, rows: list[dict[str, Any]]
) -> int:
    """Replace all tickers of an exchange with the freshly fetched ones."""
    fetched_at = _now()
    df = pl.DataFrame(
        rows,
        schema={
            "exchange_id": pl.Utf8,
            "base": pl.Utf8,
            "target": pl.Utf8,
            "pair": pl.Utf8,
            "volume_usd": pl.Float64,
            "trust_score": pl.Utf8,
            "last_traded_at": pl.Datetime,
        },
    ).with_columns(fetched_at=pl.lit(fetched_at))
    with WRITE_LOCK, _transaction(con):
        con.execute("DELETE FROM exchange_tickers WHERE exchange_id = ?", [exchange_id])
        con.execute(
            "INSERT INTO exchange_tickers SELECT exchange_id, base, target, pair, "
            "volume_usd, trust_score, last_traded_at, fetched_at FROM df"
        )
    return df.height


def set_refresh_meta(
    con: duckdb.DuckDBPyConnection,
    dataset: str,
    status: str,
    rows: int | None = None,
    error: str | None = None,
    last_refresh: datetime | None = None,
) -> None:
    with WRITE_LOCK:
        con.execute(
            """
            INSERT INTO refresh_meta (dataset, last_refresh, status, rows, error)
            VALUES (?, ?, ?, ?, ?)
            ON CONFLICT (dataset) DO UPDATE SET
                last_refresh = excluded.last_refresh,
                status = excluded.status,
                rows = excluded.rows,
                error = excluded.error
            """,
            [dataset, last_refresh or _now(), status, rows, error],
        )


# --- App state (persisted UI preferences) ----------------------------------
def set_state(con: duckdb.DuckDBPyConnection, key: str, value: Any) -> None:
    """Persist a JSON-serializable UI preference."""
    with WRITE_LOCK:
        con.execute(
            "INSERT INTO app_state (key, value) VALUES (?, ?) "
            "ON CONFLICT (key) DO UPDATE SET value = excluded.value",
            [key, json.dumps(value)],
        )


def get_state(con: duckdb.DuckDBPyConnection, key: str, default: Any = None) -> Any:
    row = con.execute("SELECT value FROM app_state WHERE key = ?", [key]).fetchone()
    return json.loads(row[0]) if row else default


# --- Reads -----------------------------------------------------------------
def get_refresh_meta(con: duckdb.DuckDBPyConnection, dataset: str) -> dict[str, Any] | None:
    row = con.execute(
        "SELECT dataset, last_refresh, status, rows, error FROM refresh_meta WHERE dataset = ?",
        [dataset],
    ).fetchone()
    if row is None:
        return None
    return dict(zip(["dataset", "last_refresh", "status", "rows", "error"], row))


def all_refresh_meta(con: duckdb.DuckDBPyConnection) -> pl.DataFrame:
    return con.execute(
        "SELECT dataset, last_refresh, status, rows, error FROM refresh_meta ORDER BY dataset"
    ).pl()


def read_exchanges(con: duckdb.DuckDBPyConnection) -> pl.DataFrame:
    return con.execute(
        "SELECT id, name, trust_score, fetched_at FROM exchanges "
        "ORDER BY trust_score DESC NULLS LAST, name"
    ).pl()


def exchange_count(con: duckdb.DuckDBPyConnection) -> int:
    return con.execute("SELECT count(*) FROM exchanges").fetchone()[0]


def tickers_fetched_at(con: duckdb.DuckDBPyConnection, exchange_id: str) -> datetime | None:
    row = con.execute(
        "SELECT max(fetched_at) FROM exchange_tickers WHERE exchange_id = ?",
        [exchange_id],
    ).fetchone()
    return row[0] if row else None


def read_tickers(con: duckdb.DuckDBPyConnection, exchange_ids: list[str]) -> pl.DataFrame:
    """Tickers for the selected exchanges, with the exchange name already resolved."""
    if not exchange_ids:
        return pl.DataFrame()
    placeholders = ", ".join(["?"] * len(exchange_ids))
    return con.execute(
        f"""
        SELECT e.name AS exchange, t.base, t.target, t.pair, t.volume_usd
        FROM exchange_tickers t
        JOIN exchanges e ON e.id = t.exchange_id
        WHERE t.exchange_id IN ({placeholders})
        """,
        exchange_ids,
    ).pl()
