"""FastAPI entrypoint exposing the UI and yfinance-backed JSON API."""
from __future__ import annotations

import threading
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI, HTTPException, Query
from fastapi.responses import HTMLResponse
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates
from starlette.requests import Request

from app import yahoo
from app.models import CompareResponse, HistoryResponse, Quote

BASE_DIR = Path(__file__).resolve().parent


def _prewarm() -> None:
    """Fan out the slow aggregations in the background so the dashboard is
    instantly populated by the time the user opens the page."""
    def _run() -> None:
        try:
            yahoo.market_breadth()
        except Exception:  # noqa: BLE001
            pass
        try:
            yahoo.market_summary()
        except Exception:  # noqa: BLE001
            pass

    threading.Thread(target=_run, name="prewarm", daemon=True).start()


@asynccontextmanager
async def lifespan(_: FastAPI):
    _prewarm()
    yield


app = FastAPI(
    title="Yahoo Finance Search",
    description="Look up quotes, charts, and compare tickers using yfinance.",
    version="0.1.0",
    lifespan=lifespan,
)

app.mount("/static", StaticFiles(directory=BASE_DIR / "static"), name="static")
templates = Jinja2Templates(directory=str(BASE_DIR / "templates"))


@app.get("/", response_class=HTMLResponse)
def index(request: Request) -> HTMLResponse:
    return templates.TemplateResponse(request, "index.html", {})


@app.get("/api/quote/{ticker}", response_model=Quote)
def quote_endpoint(ticker: str) -> Quote:
    try:
        data = yahoo.get_quote(ticker)
    except yahoo.TickerNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except Exception as exc:  # noqa: BLE001 - surface upstream errors clearly
        raise HTTPException(status_code=502, detail=f"yfinance error: {exc}") from exc
    return Quote(**data)


@app.get("/api/history/{ticker}", response_model=HistoryResponse)
def history_endpoint(
    ticker: str,
    period: str = Query("1mo", pattern="^(1d|5d|1mo|3mo|6mo|1y|2y|5y|10y|ytd|max)$"),
    interval: str = Query("1d", pattern="^(1m|2m|5m|15m|30m|60m|90m|1h|1d|5d|1wk|1mo|3mo)$"),
) -> HistoryResponse:
    try:
        data = yahoo.get_history(ticker, period=period, interval=interval)
    except yahoo.TickerNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except Exception as exc:  # noqa: BLE001
        raise HTTPException(status_code=502, detail=f"yfinance error: {exc}") from exc
    return HistoryResponse(**data)


@app.get("/api/compare", response_model=CompareResponse)
def compare_endpoint(
    symbols: str = Query(..., description="Comma-separated tickers, e.g. AAPL,MSFT,GOOGL"),
) -> CompareResponse:
    raw = [s.strip() for s in symbols.split(",") if s.strip()]
    if not raw:
        raise HTTPException(status_code=400, detail="Provide at least one ticker in `symbols`.")
    if len(raw) > 10:
        raise HTTPException(status_code=400, detail="Compare supports up to 10 symbols per request.")

    quotes: list[Quote] = []
    for sym in raw:
        try:
            data = yahoo.get_quote(sym)
            quotes.append(Quote(**data))
        except yahoo.TickerNotFoundError:
            # Skip unknown tickers in compare so a single typo doesn't blow up the request.
            continue
        except Exception as exc:  # noqa: BLE001
            raise HTTPException(status_code=502, detail=f"yfinance error for {sym}: {exc}") from exc

    return CompareResponse(quotes=quotes)


@app.get("/health")
def health() -> dict[str, str]:
    return {"status": "ok"}


@app.get("/api/market/summary")
def market_summary_endpoint() -> dict:
    """Aggregated snapshot of major indices + bellwether tickers for the dashboard."""
    try:
        return yahoo.market_summary()
    except Exception as exc:  # noqa: BLE001
        raise HTTPException(status_code=502, detail=f"yfinance error: {exc}") from exc
