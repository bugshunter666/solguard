"""Jupiter price and quote helpers (free public endpoints, no API key).

Two endpoints are used:

* ``lite-api.jup.ag/price/v3`` - USD price and on-chain liquidity per mint.
* ``lite-api.jup.ag/swap/v1/quote`` - a real swap route, which is the only
  honest way to answer "could I actually sell this?". A quote that fails is a
  token nobody can exit.
"""

from __future__ import annotations

import json
import random
import time
import urllib.error
import urllib.parse
import urllib.request
from dataclasses import dataclass
from typing import Any, Dict, Iterable, List, Optional

PRICE_URL = "https://lite-api.jup.ag/price/v3"
QUOTE_URL = "https://lite-api.jup.ag/swap/v1/quote"
USDC_MINT = "EPjFWdd5AufqSSqeM2qN1xzybapC8G4wEGGkZwyTDt1v"

USER_AGENT = "solguard/0.1"

# Jupiter answers a quote for a dead token with these error codes.
NOT_TRADABLE = "TOKEN_NOT_TRADABLE"
NO_ROUTES = "NO_ROUTES_FOUND"


class JupiterError(RuntimeError):
    """Raised when Jupiter cannot be reached at all."""


@dataclass
class PriceInfo:
    usd_price: Optional[float]
    liquidity: Optional[float]
    decimals: Optional[int]
    launchpad: Optional[str] = None


@dataclass
class QuoteResult:
    ok: bool
    out_amount_raw: Optional[int] = None
    price_impact_pct: Optional[float] = None
    error_code: Optional[str] = None
    error_message: Optional[str] = None
    hops: Optional[int] = None


def parse_prices(payload: Dict[str, Any]) -> Dict[str, PriceInfo]:
    prices: Dict[str, PriceInfo] = {}
    for mint, item in (payload or {}).items():
        if not isinstance(item, dict):
            continue
        prices[mint] = PriceInfo(
            usd_price=item.get("usdPrice"),
            liquidity=item.get("liquidity"),
            decimals=item.get("decimals"),
            launchpad=item.get("launchpad"),
        )
    return prices


def parse_quote(payload: Dict[str, Any]) -> QuoteResult:
    if not payload:
        return QuoteResult(ok=False, error_code="EMPTY_RESPONSE")
    if payload.get("error") or payload.get("errorCode"):
        return QuoteResult(
            ok=False,
            error_code=payload.get("errorCode") or "ERROR",
            error_message=payload.get("error"),
        )
    try:
        out_amount = int(payload["outAmount"])
    except (KeyError, TypeError, ValueError):
        return QuoteResult(ok=False, error_code="BAD_RESPONSE")
    impact = payload.get("priceImpactPct")
    try:
        impact_value = abs(float(impact)) if impact is not None else None
    except (TypeError, ValueError):
        impact_value = None
    route = payload.get("routePlan") or []
    return QuoteResult(
        ok=True,
        out_amount_raw=out_amount,
        price_impact_pct=impact_value,
        hops=len(route) if isinstance(route, list) else None,
    )


class Jupiter:
    def __init__(self, timeout: float = 20.0, max_retries: int = 4, min_interval: float = 0.1) -> None:
        self.timeout = timeout
        self.max_retries = max_retries
        self.min_interval = min_interval
        self._last_call = 0.0

    def _throttle(self) -> None:
        wait = self.min_interval - (time.monotonic() - self._last_call)
        if wait > 0:
            time.sleep(wait)
        self._last_call = time.monotonic()

    def _get(self, url: str) -> Dict[str, Any]:
        last_error: Optional[Exception] = None
        for attempt in range(self.max_retries + 1):
            self._throttle()
            request = urllib.request.Request(url, headers={"User-Agent": USER_AGENT, "Accept": "application/json"})
            try:
                with urllib.request.urlopen(request, timeout=self.timeout) as response:
                    return json.loads(response.read().decode("utf-8"))
            except urllib.error.HTTPError as exc:
                body = ""
                try:
                    body = exc.read().decode("utf-8", "replace")
                except Exception:  # pragma: no cover - defensive
                    pass
                if exc.code == 429 and attempt < self.max_retries:
                    time.sleep(min(8.0, 0.8 * (2 ** attempt)) + random.uniform(0, 0.3))
                    continue
                if exc.code >= 500 and attempt < self.max_retries:
                    time.sleep(min(8.0, 0.8 * (2 ** attempt)))
                    continue
                if exc.code == 400:
                    # Jupiter reports "this token cannot be sold" as a 400 body.
                    try:
                        return json.loads(body)
                    except json.JSONDecodeError:
                        return {"errorCode": "HTTP_400", "error": body[:200]}
                last_error = JupiterError(f"HTTP {exc.code} from Jupiter: {body[:200]}")
                if attempt < self.max_retries:
                    time.sleep(min(8.0, 0.8 * (2 ** attempt)))
                    continue
                raise last_error
            except (urllib.error.URLError, TimeoutError, json.JSONDecodeError) as exc:
                last_error = JupiterError(f"Jupiter request failed: {exc}")
                if attempt < self.max_retries:
                    time.sleep(min(8.0, 0.8 * (2 ** attempt)))
                    continue
                raise last_error
        raise last_error or JupiterError("Jupiter request failed")

    def prices(self, mints: Iterable[str]) -> Dict[str, PriceInfo]:
        unique = list(dict.fromkeys(mints))
        out: Dict[str, PriceInfo] = {}
        for start in range(0, len(unique), 50):
            chunk = unique[start : start + 50]
            query = urllib.parse.urlencode({"ids": ",".join(chunk)})
            out.update(parse_prices(self._get(f"{PRICE_URL}?{query}")))
        return out

    def sell_quote(
        self,
        mint: str,
        raw_amount: int,
        output_mint: str = USDC_MINT,
        slippage_bps: int = 100,
    ) -> QuoteResult:
        if raw_amount <= 0:
            return QuoteResult(ok=False, error_code="ZERO_AMOUNT")
        query = urllib.parse.urlencode(
            {
                "inputMint": mint,
                "outputMint": output_mint,
                "amount": str(raw_amount),
                "slippageBps": str(slippage_bps),
                "restrictIntermediateTokens": "true",
            }
        )
        return parse_quote(self._get(f"{QUOTE_URL}?{query}"))
