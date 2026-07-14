"""Tests for the yfinance wrapper.

These tests make live network calls to Yahoo Finance. Mark them as integration
tests so you can skip them in quick offline loops:

    uv run pytest -m "not integration"
"""
from __future__ import annotations

import pytest

from app import yahoo


pytestmark = pytest.mark.integration


def test_get_quote_returns_expected_fields():
    quote = yahoo.get_quote("AAPL")
    assert quote["symbol"] == "AAPL"
    assert quote["last_price"] is not None
    assert isinstance(quote["last_price"], float)
    assert quote["change"] is not None


def test_get_history_returns_points():
    history = yahoo.get_history("AAPL", period="5d", interval="1d")
    assert history["symbol"] == "AAPL"
    assert history["period"] == "5d"
    assert len(history["points"]) > 0
    first = history["points"][0]
    assert {"t", "open", "high", "low", "close", "volume"} <= set(first.keys())


def test_unknown_ticker_raises():
    with pytest.raises(yahoo.TickerNotFoundError):
        yahoo.get_quote("ZZZZZZ_NOT_A_REAL_TICKER_XYZ")


def test_compare_skips_invalid_tickers():
    # Mixed valid + invalid: should quietly skip the invalid one.
    data = yahoo.compare(["AAPL", "ZZZZZZ_NOT_A_REAL_TICKER_XYZ"])
    symbols = [q["symbol"] for q in data["quotes"]]
    assert "AAPL" in symbols
    assert "ZZZZZZ_NOT_A_REAL_TICKER_XYZ" not in symbols
