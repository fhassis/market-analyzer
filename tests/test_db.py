import pytest

from market_analyzer import db


@pytest.fixture
def con():
    c = db.connect(":memory:")
    db.upsert_exchanges(
        c,
        [
            {"id": "a", "name": "A", "trust_score": 1},
            {"id": "b", "name": "B", "trust_score": 1},
        ],
    )
    return c


def test_concurrent_reader_sees_old_data_during_replace(con):
    """A reader must never observe the table empty mid-refresh (atomic replace)."""
    reader = con.cursor()
    con.execute("BEGIN TRANSACTION")
    con.execute("DELETE FROM exchanges")
    assert reader.execute("SELECT count(*) FROM exchanges").fetchone()[0] == 2
    con.execute("ROLLBACK")


def test_interrupted_replace_rolls_back(con):
    """An exception mid-transaction leaves the previous data intact, not empty."""
    with pytest.raises(RuntimeError):
        with db._transaction(con):
            con.execute("DELETE FROM exchanges")
            raise RuntimeError("killed mid-refresh")
    assert db.exchange_count(con) == 2


def test_successful_replace(con):
    db.upsert_exchanges(con, [{"id": "x", "name": "X", "trust_score": 1}])
    assert db.exchange_count(con) == 1


def test_app_state_round_trip(con):
    assert db.get_state(con, "k", []) == []
    db.set_state(con, "k", ["binance", "okx"])
    assert db.get_state(con, "k") == ["binance", "okx"]
    db.set_state(con, "k", ["kraken"])
    assert db.get_state(con, "k") == ["kraken"]
