"""Wrapper around yfinance for quote, history, and compare endpoints."""
from __future__ import annotations

import threading
import time
from typing import Any

import pandas as pd
import yfinance as yf


# A small per-call cache to dedupe Yahoo round-trips for slow aggregations
# like breadth (which fans out to ~80 symbols). 30s TTL is short enough to feel
# "live" but long enough that a frantic refresh button doesn't hammer Yahoo.
_CACHE: dict[str, tuple[float, Any]] = {}
_CACHE_LOCK = threading.Lock()
_CACHE_TTL_SECONDS = 30.0


def _cache_get(key: str) -> Any | None:
    now = time.monotonic()
    with _CACHE_LOCK:
        entry = _CACHE.get(key)
        if entry is None:
            return None
        ts, value = entry
        if now - ts > _CACHE_TTL_SECONDS:
            _CACHE.pop(key, None)
            return None
        return value


def _cache_set(key: str, value: Any) -> None:
    with _CACHE_LOCK:
        _CACHE[key] = (time.monotonic(), value)


class TickerNotFoundError(Exception):
    """Raised when yfinance returns no data for a symbol."""


def _safe(value: Any) -> Any:
    """Convert pandas/numpy scalars to native Python types so Pydantic can serialize them."""
    if value is None:
        return None
    if isinstance(value, float) and pd.isna(value):
        return None
    try:
        if pd.isna(value):
            return None
    except (TypeError, ValueError):
        pass
    if hasattr(value, "item"):
        try:
            return value.item()
        except Exception:  # noqa: BLE001
            return value
    return value


def _get(info: Any, *keys: str) -> Any:
    """Look up the first present key. Supports both snake_case (yfinance 0.x)
    and camelCase (yfinance 1.x) so the wrapper works across versions."""
    for key in keys:
        try:
            value = info[key]
        except Exception:  # noqa: BLE001 - KeyError / TypeError / missing
            continue
        if value is not None:
            return _safe(value)
    return None


def get_quote(symbol: str) -> dict[str, Any]:
    """Return a normalized quote snapshot for a single ticker."""
    ticker = yf.Ticker(symbol)
    info = ticker.fast_info

    # Try legacy snake_case first, then new camelCase (yfinance 1.x renamed these).
    last = _get(info, "last_price", "lastPrice")
    if last is None:
        raise TickerNotFoundError(f"No quote data for {symbol!r}")

    prev = _get(info, "previous_close", "previousClose", "regularMarketPreviousClose")
    change = None
    change_pct = None
    if last is not None and prev not in (None, 0):
        change = last - prev
        change_pct = (change / prev) * 100

    return {
        "symbol": symbol.upper(),
        "short_name": _get(info, "short_name", "long_name") or symbol.upper(),
        "currency": _get(info, "currency") or "USD",
        "exchange": _get(info, "exchange"),
        "last_price": last,
        "previous_close": prev,
        "change": change,
        "change_pct": change_pct,
        "day_high": _get(info, "day_high", "dayHigh"),
        "day_low": _get(info, "day_low", "dayLow"),
        "year_high": _get(info, "year_high", "yearHigh"),
        "year_low": _get(info, "year_low", "yearLow"),
        "volume": _get(info, "last_volume", "lastVolume", "volume"),
        "market_cap": _get(info, "market_cap", "marketCap"),
    }


def get_history(
    symbol: str,
    period: str = "1mo",
    interval: str = "1d",
) -> dict[str, Any]:
    """Return OHLC history suitable for charting."""
    ticker = yf.Ticker(symbol)
    df = ticker.history(period=period, interval=interval)
    if df.empty:
        raise TickerNotFoundError(f"No history for {symbol!r}")

    df = df.reset_index()
    # yfinance uses either 'Date' (daily+) or 'Datetime' (intraday)
    date_col = "Datetime" if "Datetime" in df.columns else "Date"

    records = []
    for _, row in df.iterrows():
        ts = row[date_col]
        records.append(
            {
                "t": ts.isoformat() if hasattr(ts, "isoformat") else str(ts),
                "open": _safe(row.get("Open")),
                "high": _safe(row.get("High")),
                "low": _safe(row.get("Low")),
                "close": _safe(row.get("Close")),
                "volume": _safe(row.get("Volume")),
            }
        )

    return {
        "symbol": symbol.upper(),
        "period": period,
        "interval": interval,
        "points": records,
    }


def compare(symbols: list[str]) -> dict[str, Any]:
    """Return a list of quote snapshots for several tickers."""
    quotes = [get_quote(s) for s in symbols if s.strip()]
    return {"quotes": quotes}


# Default basket shown on the dashboard. Mixes broad-market indices
# with a few bellwether tickers so the snapshot captures sector context.
DEFAULT_MARKET_SYMBOLS: list[str] = [
    "^GSPC",   # S&P 500
    "^DJI",    # Dow Jones Industrial Average
    "^IXIC",   # Nasdaq Composite
    "^RUT",    # Russell 2000
    "^VIX",    # CBOE Volatility Index
    "AAPL",    # bellwether large-cap
    "NVDA",    # AI / semiconductor sentiment proxy
    "BTC-USD", # crypto proxy
]

# US sector ETFs (State Street / Select Sector SPDRs). Lightweight proxies
# for sector performance to power the heat-map.
SECTOR_ETFS: list[dict[str, str]] = [
    {"symbol": "XLF", "name": "Financials"},
    {"symbol": "XLE", "name": "Energy"},
    {"symbol": "XLK", "name": "Technology"},
    {"symbol": "XLV", "name": "Health Care"},
    {"symbol": "XLY", "name": "Consumer Discretionary"},
    {"symbol": "XLP", "name": "Consumer Staples"},
    {"symbol": "XLI", "name": "Industrials"},
    {"symbol": "XLU", "name": "Utilities"},
    {"symbol": "XLB", "name": "Materials"},
    {"symbol": "XLRE", "name": "Real Estate"},
    {"symbol": "XLC", "name": "Comm. Services"},
]

# Volatility & rates row — drives so many swing setups.
VOL_RATES_SYMBOLS: list[dict[str, str]] = [
    {"symbol": "^VIX",   "name": "VIX (Fear)",       "fmt": "p"},
    {"symbol": "^VXN",   "name": "VXN (NDX Vol)",    "fmt": "p"},
    {"symbol": "^TNX",   "name": "10Y Yield",        "fmt": "yield"},
    {"symbol": "^TYX",   "name": "30Y Yield",        "fmt": "yield"},
    {"symbol": "DX-Y.NYB", "name": "Dollar Index",   "fmt": "p"},
    {"symbol": "GC=F",   "name": "Gold",             "fmt": "p"},
    {"symbol": "CL=F",   "name": "Crude Oil",        "fmt": "p"},
]


def get_sparkline(symbol: str, period: str = "5d", interval: str = "1h") -> list[float | None]:
    """Return a list of close prices for a small intraday sparkline."""
    try:
        df = yf.Ticker(symbol).history(period=period, interval=interval)
    except Exception:  # noqa: BLE001 - yfinance raises many things
        return []
    if df.empty or "Close" not in df.columns:
        return []
    return [_safe(v) for v in df["Close"].tolist()]


def _safe_pct(value: Any) -> float | None:
    v = _safe(value)
    if v is None:
        return None
    try:
        f = float(v)
    except (TypeError, ValueError):
        return None
    return f if f == f else None  # NaN guard


def _period_change_pct(symbol: str, period: str) -> float | None:
    """Compute % change between price `period` ago and the most recent close."""
    try:
        df = yf.Ticker(symbol).history(period=period, interval="1d")
    except Exception:  # noqa: BLE001
        return None
    if df.empty or len(df) < 2 or "Close" not in df.columns:
        return None
    first = _safe(df["Close"].iloc[0])
    last = _safe(df["Close"].iloc[-1])
    if first in (None, 0) or last is None:
        return None
    return (last - first) / first * 100.0


def _breadth_one(sym: str) -> tuple[int, int, int] | None:
    """Compute (above_50, above_200, ad_delta) for a single symbol. None if skipped."""
    try:
        df = yf.Ticker(sym).history(period="1y", interval="1d")
    except Exception:  # noqa: BLE001
        return None
    if df.empty or len(df) < 60 or "Close" not in df.columns:
        return None
    close = df["Close"]
    last = _safe(close.iloc[-1])
    if last is None:
        return None
    ma50 = _safe(close.tail(50).mean())
    ma200 = _safe(close.tail(200).mean()) if len(close) >= 200 else None
    prev = _safe(close.iloc[-2])
    return (
        int(ma50 is not None and last > ma50),
        int(ma200 is not None and last > ma200),
        int(1 if (prev is not None and last > prev) else -1 if prev is not None else 0),
    )


def market_breadth() -> dict[str, Any]:
    """% of S&P 500 constituents currently above their 50-/200-day MA.

    Fans out in parallel across a curated cross-section of mega/large S&P 500
    names. Result is cached for 30s so repeated dashboard refreshes don't
    hammer Yahoo.
    """
    cached = _cache_get("breadth")
    if cached is not None:
        return cached

    universe: list[str] = [
        "AAPL","MSFT","GOOGL","AMZN","META","NVDA","TSLA","BRK-B","JPM","V",
        "JNJ","WMT","PG","HD","MA","XOM","ABBV","CVX","KO","PEP",
        "PFE","COST","AVGO","MRK","DIS","ABT","CSCO","ACN","DHR","VZ",
        "ADBE","NFLX","CRM","INTC","AMD","QCOM","HON","NEE","UPS","IBM",
        "BA","CAT","GS","MS","BLK","SCHW","AXP","LOW","TGT","SBUX",
        "MCD","NKE","ORCL","TXN","UNH","BMY","GILD","AMGN","MDT","SYK",
        "BKNG","MAR","HLT","SLB","BKR","OXY","PSX","VLO","MPC","OKE",
        "ETN","PH","ROK","DE","CI","HUM","CNC","MO","PM","STZ",
        "MNST","KDP","CHRW","RSG","WM","CL","KMB","EL","EOG","FANG",
        "SNPS","PTC","WDAY","TEAM","NOW","DDOG","NET","CRWD","OKTA","FTNT",
    ]
    universe = list(dict.fromkeys(universe))

    above_50 = 0
    above_200 = 0
    sampled = 0
    ad_line_proxy = 0

    from concurrent.futures import ThreadPoolExecutor
    with ThreadPoolExecutor(max_workers=12) as ex:
        for res in ex.map(_breadth_one, universe):
            if res is None:
                continue
            sampled += 1
            a50, a200, ad = res
            above_50 += a50
            above_200 += a200
            ad_line_proxy += ad

    pct_above_50 = (above_50 / sampled * 100.0) if sampled else None
    pct_above_200 = (above_200 / sampled * 100.0) if sampled else None

    def label(p):
        if p is None:
            return ("Unknown", "flat")
        if p >= 70: return ("Healthy uptrend", "up")
        if p >= 50: return ("Mixed / constructive", "up")
        if p >= 30: return ("Deteriorating", "down")
        return ("Bearish breadth", "down")

    result = {
        "breadth_50dma": {"pct_above": pct_above_50, "sampled": sampled,
                          "label": label(pct_above_50)[0],
                          "tone": label(pct_above_50)[1]},
        "breadth_200dma": {"pct_above": pct_above_200, "sampled": sampled,
                           "label": label(pct_above_200)[0],
                           "tone": label(pct_above_200)[1]},
        "ad_line_proxy": ad_line_proxy,
    }
    _cache_set("breadth", result)
    return result


def market_summary(symbols: list[str] | None = None) -> dict[str, Any]:
    """Return quotes + sparklines for the dashboard, plus breadth, regime, sectors.

    Result is cached for 30s to keep the dashboard snappy under repeated
    refreshes / 60s auto-refresh without hammering Yahoo.
    """
    target_key = ",".join(symbols) if symbols else "default"
    cached = _cache_get(f"market_summary:{target_key}")
    if cached is not None:
        return cached

    targets = symbols or DEFAULT_MARKET_SYMBOLS
    entries: list[dict[str, Any]] = []
    by_symbol: dict[str, dict[str, Any]] = {}
    for sym in targets:
        try:
            quote = get_quote(sym)
        except TickerNotFoundError:
            continue
        except Exception:  # noqa: BLE001
            continue
        spark = get_sparkline(sym, period="5d", interval="1h")
        merged = {**quote, "sparkline": spark}
        entries.append(merged)
        by_symbol[sym] = merged

    # === Volatility + rates row ===
    vol_rates: list[dict[str, Any]] = []
    for cfg in VOL_RATES_SYMBOLS:
        try:
            q = get_quote(cfg["symbol"])
        except TickerNotFoundError:
            continue
        except Exception:  # noqa: BLE001
            continue
        spark = get_sparkline(cfg["symbol"], period="5d", interval="1h")
        vol_rates.append(
            {
                "symbol": cfg["symbol"],
                "name": cfg["name"],
                "fmt": cfg["fmt"],
                "last_price": q.get("last_price"),
                "change_pct": q.get("change_pct"),
                "sparkline": spark,
            }
        )

    # === Sector heat-map data ===
    sectors: list[dict[str, Any]] = []
    for s in SECTOR_ETFS:
        try:
            q = get_quote(s["symbol"])
        except TickerNotFoundError:
            continue
        except Exception:  # noqa: BLE001
            continue
        sectors.append(
            {
                "symbol": s["symbol"],
                "name": s["name"],
                "last_price": q.get("last_price"),
                "change_pct": q.get("change_pct"),
            }
        )

    # === Market regime classification based on VIX + S&P 500 direction ===
    regime = classify_regime(by_symbol.get("^VIX"), by_symbol.get("^GSPC"))

    # === Market breadth ===
    breadth = market_breadth()

    result = {
        "entries": entries,
        "sectors": sectors,
        "vol_rates": vol_rates,
        "regime": regime,
        "breadth": breadth,
    }
    _cache_set(f"market_summary:{target_key}", result)
    return result


def classify_regime(
    vix_entry: dict[str, Any] | None,
    spx_entry: dict[str, Any] | None,
) -> dict[str, str]:
    """Translate VIX level + S&P 500 intraday change into a regime label.

    | VIX      | S&P 500 direction | Regime      |
    |----------|-------------------|-------------|
    | < 15     | up                | Risk-on     |
    | < 20     | ~                 | Risk-on     |
    | < 20     | down              | Cautious    |
    | 20–30    | any               | Risk-off    |
    | >= 30    | any               | Stressed    |
    """
    if vix_entry is None or spx_entry is None:
        return {"label": "Unknown", "tone": "flat"}

    vix = _safe_pct(vix_entry.get("last_price"))
    spx_chg = _safe_pct(spx_entry.get("change_pct"))

    if vix is None or spx_chg is None:
        return {"label": "Unknown", "tone": "flat"}

    if vix >= 30:
        return {"label": "Stressed", "tone": "down"}
    if vix >= 20:
        return {"label": "Risk-off", "tone": "down"}
    if vix < 15 and spx_chg > 0:
        return {"label": "Risk-on", "tone": "up"}
    if vix < 20 and spx_chg > -0.3:
        return {"label": "Risk-on", "tone": "up"}
    return {"label": "Cautious", "tone": "down"}
