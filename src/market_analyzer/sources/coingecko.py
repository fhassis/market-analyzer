"""Client for the public CoinGecko API (free tier).

No Streamlit dependency. Returns dicts/lists already normalized for the persistence
layer. The demo key is optional (it only raises the rate limit).
"""

from __future__ import annotations

import time
from datetime import datetime, timezone
from typing import Any, Callable, Iterator

import httpx

from market_analyzer import config


class CoinGeckoError(RuntimeError):
    pass


class CoinGeckoClient:
    def __init__(
        self,
        base_url: str = config.COINGECKO_BASE_URL,
        api_key: str | None = config.COINGECKO_DEMO_API_KEY,
        timeout: float = 30.0,
    ) -> None:
        headers = {"accept": "application/json"}
        if api_key:
            headers["x-cg-demo-api-key"] = api_key
        self._client = httpx.Client(base_url=base_url, headers=headers, timeout=timeout)

    def close(self) -> None:
        self._client.close()

    def __enter__(self) -> "CoinGeckoClient":
        return self

    def __exit__(self, *exc: object) -> None:
        self.close()

    # --- low level ---------------------------------------------------------
    def _get(self, path: str, params: dict[str, Any] | None = None, retries: int = 3) -> Any:
        last_exc: Exception | None = None
        for attempt in range(retries):
            resp = self._client.get(path, params=params)
            if resp.status_code == 429:
                # Rate limited: honor Retry-After or back off.
                wait = float(resp.headers.get("retry-after", 2 ** attempt * 2))
                time.sleep(wait)
                last_exc = CoinGeckoError("429 Too Many Requests")
                continue
            try:
                resp.raise_for_status()
            except httpx.HTTPStatusError as exc:  # noqa: PERF203
                raise CoinGeckoError(f"{path} -> {exc}") from exc
            return resp.json()
        raise CoinGeckoError(f"{path}: retries exhausted") from last_exc

    # --- exchanges ---------------------------------------------------------
    def list_exchanges(self, per_page: int = 250, max_pages: int = 4) -> list[dict[str, Any]]:
        """List of exchanges (id, name, trust_score) for the multiselect."""
        out: list[dict[str, Any]] = []
        for page in range(1, max_pages + 1):
            data = self._get(
                "/exchanges", {"per_page": per_page, "page": page}
            )
            if not data:
                break
            for ex in data:
                out.append(
                    {
                        "id": ex["id"],
                        "name": ex.get("name") or ex["id"],
                        "trust_score": ex.get("trust_score"),
                    }
                )
            if len(data) < per_page:
                break
            time.sleep(config.PAGE_SLEEP_SECONDS)
        return out

    def exchange_tickers(
        self,
        exchange_id: str,
        on_page: Callable[[int, int], None] | None = None,
    ) -> Iterator[dict[str, Any]]:
        """Iterate all tickers of an exchange, paginating until exhausted.

        ``volume_usd`` comes from ``converted_volume.usd``. Pairs without a USD
        volume are dropped (they are useless for comparing liquidity). If given,
        ``on_page(page, rows_so_far)`` is called after each fetched page (for
        progress reporting).
        """
        rows_so_far = 0
        for page in range(1, config.MAX_TICKER_PAGES + 1):
            payload = self._get(
                f"/exchanges/{exchange_id}/tickers",
                {"page": page, "order": "volume_desc", "depth": "false"},
            )
            tickers = payload.get("tickers") if isinstance(payload, dict) else None
            if not tickers:
                break
            for t in tickers:
                base = (t.get("base") or "").upper()
                target = (t.get("target") or "").upper()
                volume_usd = (t.get("converted_volume") or {}).get("usd")
                if not base or not target or volume_usd is None:
                    continue
                rows_so_far += 1
                yield {
                    "exchange_id": exchange_id,
                    "base": base,
                    "target": target,
                    "pair": f"{base}/{target}",
                    "volume_usd": float(volume_usd),
                    "trust_score": t.get("trust_score"),
                    "last_traded_at": _parse_dt(t.get("last_traded_at")),
                }
            if on_page is not None:
                on_page(page, rows_so_far)
            if len(tickers) < 100:
                break
            time.sleep(config.PAGE_SLEEP_SECONDS)


def _parse_dt(value: str | None) -> datetime | None:
    if not value:
        return None
    try:
        dt = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError:
        return None
    # Normalize to naive UTC, consistent with db._now().
    if dt.tzinfo is not None:
        dt = dt.astimezone(timezone.utc).replace(tzinfo=None)
    return dt
