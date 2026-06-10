"""Central app configuration: paths, URLs and freshness thresholds.

No Streamlit dependency — importable by any layer (UI, data, tests).
"""

from __future__ import annotations

import os
from datetime import timedelta
from pathlib import Path

# Project root (…/market-analyzer), three levels above this file.
PROJECT_ROOT = Path(__file__).resolve().parents[2]

DATA_DIR = PROJECT_ROOT / "data"
DB_PATH = DATA_DIR / "market.duckdb"

# --- CoinGecko -------------------------------------------------------------
COINGECKO_BASE_URL = "https://api.coingecko.com/api/v3"
# Demo key is optional; it only raises the rate limit. Read from the environment.
COINGECKO_DEMO_API_KEY = os.environ.get("COINGECKO_DEMO_API_KEY") or None

# --- alternative.me (Fear & Greed, future increment) -----------------------
FEAR_GREED_URL = "https://api.alternative.me/fng/"

# --- Freshness thresholds --------------------------------------------------
# Past these intervals data is considered stale and triggers a refresh.
EXCHANGES_MAX_AGE = timedelta(hours=12)
TICKERS_MAX_AGE = timedelta(hours=6)

# Pause between pages when paginating tickers, to respect the rate limit.
PAGE_SLEEP_SECONDS = 1.5
# Page cap per exchange (guard against huge exchanges).
MAX_TICKER_PAGES = 20
