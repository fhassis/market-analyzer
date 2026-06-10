# market-analyzer

Personal crypto analysis tool for decision support. A **multipage Streamlit** app, built
incrementally. Data comes from **CoinGecko** (public, free tier), persisted in **DuckDB**
and transformed with **Polars**.

## Run

```bash
uv run streamlit run src/market_analyzer/app.py
```

Opens at http://localhost:8501. No API key required — the public CoinGecko tier is enough.
On the first start the exchange list is downloaded in the **background** (status in the
sidebar); the database lives at `data/market.duckdb`.

Optional, to raise the rate limit, use a free CoinGecko *demo key*:

```bash
export COINGECKO_DEMO_API_KEY=your_key
uv run streamlit run src/market_analyzer/app.py
```

## Pages

- **Exchange Comparison** — pick exchanges in a multiselect and see a pair x exchange table
  with each pair's liquidity (24h volume in USD). Empty cell = pair not listed there. The
  coin filter shows where a coin is listed, against what (USDT, BTC, …) and where it has the
  most liquidity. Tickers are cached in DuckDB.
- **Market Overview** — *next increment*: CoinMarketCap-style treemap (market cap x 24h
  change), top gainers/losers, total market cap and the Fear & Greed Index.

## Architecture

The data layer is **decoupled from Streamlit** (pure functions), so the UI can be swapped
later without rewriting the analysis:

```
src/market_analyzer/
  app.py            # entrypoint (st.navigation) + triggers the startup refresh
  config.py         # paths, URLs, freshness thresholds
  db.py             # DuckDB: singleton connection, schema, upsert/query
  transforms.py     # pure pivots/transformations (Polars)
  refresh.py        # RefreshManager: background refresh + on-demand fetch
  sources/          # API clients (CoinGecko, Fear & Greed)
  ui/sidebar.py     # last-update indicator + manual refresh
  views/            # pages
```

## Tests

```bash
uv run pytest
```
