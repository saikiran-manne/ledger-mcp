"""Pydantic v2 models and reusable constrained types for tool inputs and outputs."""

from __future__ import annotations

import datetime as dt
from decimal import Decimal
from enum import StrEnum
from typing import Annotated

from pydantic import AfterValidator, BaseModel, BeforeValidator, ConfigDict, Field

# ISO-4217 codes accepted by the server (a fixed, commonly used subset).
SUPPORTED_CURRENCIES: frozenset[str] = frozenset(
    {
        "AED", "ARS", "AUD", "BRL", "CAD", "CHF", "CLP", "CNY", "COP", "CZK",
        "DKK", "EGP", "EUR", "GBP", "HKD", "HUF", "IDR", "ILS", "INR", "JPY",
        "KES", "KRW", "MXN", "MYR", "NGN", "NOK", "NZD", "PEN", "PHP", "PKR",
        "PLN", "RON", "SAR", "SEK", "SGD", "THB", "TRY", "TWD", "UAH", "USD",
        "VND", "ZAR",
    }
)  # fmt: skip


def _normalise_code(value: object) -> object:
    return value.strip().upper() if isinstance(value, str) else value


def _check_currency(value: str) -> str:
    if value not in SUPPORTED_CURRENCIES:
        raise ValueError(f"unsupported currency {value!r}; use a 3-letter ISO-4217 code like EUR")
    return value


CurrencyCode = Annotated[
    str,
    BeforeValidator(_normalise_code),
    Field(min_length=3, max_length=3, description="ISO-4217 currency code, e.g. EUR or USD."),
    AfterValidator(_check_currency),
]

PositiveMoney = Annotated[
    Decimal,
    Field(gt=0, max_digits=12, decimal_places=2, description="Amount > 0, max 2 decimals."),
]


class Category(StrEnum):
    FOOD = "food"
    TRANSPORT = "transport"
    HOUSING = "housing"
    UTILITIES = "utilities"
    SOFTWARE = "software"
    TRAVEL = "travel"
    OFFICE = "office"
    OTHER = "other"


class _Out(BaseModel):
    model_config = ConfigDict(from_attributes=True)


class ExpenseOut(_Out):
    id: int
    amount: Decimal
    currency: str
    category: Category
    date: dt.date
    note: str | None
    created_at: dt.datetime
