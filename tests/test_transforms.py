import polars as pl

from market_analyzer.transforms import build_comparison


def _sample() -> pl.DataFrame:
    return pl.DataFrame(
        {
            "exchange": ["Binance", "Binance", "Coinbase", "Coinbase", "Kraken"],
            "base": ["BTC", "ETH", "BTC", "SOL", "ETH"],
            "target": ["USDT", "USDT", "USD", "USD", "BTC"],
            "pair": ["BTC/USDT", "ETH/USDT", "BTC/USD", "SOL/USD", "ETH/BTC"],
            "volume_usd": [100.0, 50.0, 80.0, 10.0, 20.0],
        }
    )


def test_pivot_shape_and_nulls():
    out = build_comparison(_sample())
    # one row per pair, one column per exchange (+ the 'pair' column)
    assert set(out.columns) == {"pair", "Binance", "Coinbase", "Kraken"}
    assert out.height == 5
    row = out.filter(pl.col("pair") == "BTC/USDT").to_dicts()[0]
    assert row["Binance"] == 100.0
    # pair not listed on the exchange -> null
    assert row["Coinbase"] is None
    assert row["Kraken"] is None


def test_sorted_by_total_liquidity():
    out = build_comparison(_sample())
    # BTC/USDT (100) must come before BTC/USD (80)
    pairs = out["pair"].to_list()
    assert pairs.index("BTC/USDT") < pairs.index("BTC/USD")


def test_coin_filter_matches_base_or_target():
    out = build_comparison(_sample(), coin="btc")  # case-insensitive
    pairs = set(out["pair"].to_list())
    # BTC as base (BTC/USDT, BTC/USD) and as target (ETH/BTC)
    assert pairs == {"BTC/USDT", "BTC/USD", "ETH/BTC"}


def test_empty_input():
    out = build_comparison(pl.DataFrame())
    assert out.is_empty()


def test_filter_no_match():
    out = build_comparison(_sample(), coin="DOGE")
    assert out.is_empty()
