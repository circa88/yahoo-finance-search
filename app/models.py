"""Pydantic response models for the API."""
from __future__ import annotations

from typing import Any

from pydantic import BaseModel, Field


class Quote(BaseModel):
    symbol: str
    short_name: str | None = None
    currency: str = "USD"
    exchange: str | None = None
    last_price: float | None = None
    previous_close: float | None = None
    change: float | None = None
    change_pct: float | None = None
    day_high: float | None = None
    day_low: float | None = None
    year_high: float | None = None
    year_low: float | None = None
    volume: int | None = None
    market_cap: float | None = None


class HistoryPoint(BaseModel):
    t: str
    open: float | None = None
    high: float | None = None
    low: float | None = None
    close: float | None = None
    volume: int | None = None


class HistoryResponse(BaseModel):
    symbol: str
    period: str
    interval: str
    points: list[HistoryPoint]


class CompareResponse(BaseModel):
    quotes: list[Quote]


class ErrorResponse(BaseModel):
    detail: str = Field(default="error")
    data: dict[str, Any] | None = None
