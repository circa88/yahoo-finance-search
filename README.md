# Yahoo Finance Search

A small FastAPI web app powered by [`yfinance`](https://pypi.org/project/yfinance/) that lets you look up quotes, view historical charts, and compare tickers side-by-side.

## Features

- 🔎 **Quote lookup** — current price, day change, volume, market cap
- 📈 **Historical chart** — OHLC line chart with selectable period / interval
- ⚖️ **Compare tickers** — side-by-side snapshot for multiple symbols

## Requirements

- [uv](https://docs.astral.sh/uv/) (an extremely fast Python package manager)

## Setup

```bash
# from the project root
uv sync
```

This installs Python 3.12 (pinned in `.python-version`) and all dependencies into a local `.venv`.

## Run

```bash
uv run uvicorn app.main:app --reload
```

Then open <http://127.0.0.1:8000> in your browser.

API docs are auto-generated at <http://127.0.0.1:8000/docs>.

## Test

```bash
uv run pytest
```

## Project layout

```
app/
  main.py        # FastAPI routes + UI serving
  yahoo.py       # yfinance wrapper (quote, history, compare)
  models.py      # Pydantic response models
  templates/
    index.html   # single-page UI
  static/
    style.css
    app.js       # fetch() calls + Chart.js
tests/
  test_yahoo.py
```

## Endpoints

| Method | Path                                        | Description                                  |
|--------|---------------------------------------------|----------------------------------------------|
| GET    | `/`                                         | Web UI                                       |
| GET    | `/api/quote/{ticker}`                       | Current quote snapshot                       |
| GET    | `/api/history/{ticker}?period=1mo&interval=1d` | OHLC time series for charts              |
| GET    | `/api/compare?symbols=AAPL,MSFT,GOOGL`      | Side-by-side snapshot for several tickers    |
