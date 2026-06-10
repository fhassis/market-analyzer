"""Fear & Greed Index client (alternative.me) — stub for the next increment.

CoinGecko does not expose this index; alternative.me is free and keyless.
"""

from __future__ import annotations

from typing import Any

import httpx

from market_analyzer import config


def latest_fear_greed() -> dict[str, Any]:
    """Return {value:int, classification:str, timestamp:int}."""
    resp = httpx.get(config.FEAR_GREED_URL, params={"limit": 1}, timeout=30.0)
    resp.raise_for_status()
    data = resp.json()["data"][0]
    return {
        "value": int(data["value"]),
        "classification": data["value_classification"],
        "timestamp": int(data["timestamp"]),
    }
