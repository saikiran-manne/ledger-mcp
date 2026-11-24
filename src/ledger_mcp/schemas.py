"""Pydantic v2 models and reusable constrained types for tool inputs and outputs."""

from __future__ import annotations

import datetime as dt
import re
from decimal import Decimal
from enum import StrEnum
from typing import Annotated, Self

from pydantic import (
    AfterValidator,
    BaseModel,
    BeforeValidator,
    ConfigDict,
    Field,
    StringConstraints,
    field_validator,
    model_validator,
)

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
    AfterValidator(_check_currency),
    Field(
        description="ISO-4217 currency code, e.g. EUR or USD.",
        json_schema_extra={"minLength": 3, "maxLength": 3},
    ),
]

_CENT = Decimal("0.01")


def _to_cents(value: Decimal) -> Decimal:
    """Normalise to exactly two decimal places (exact, since at most 2 are allowed)."""
    return value.quantize(_CENT)


PositiveMoney = Annotated[
    Decimal,
    Field(gt=0, max_digits=12, decimal_places=2, description="Amount > 0, max 2 decimals."),
    AfterValidator(_to_cents),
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

    @field_validator("created_at")
    @classmethod
    def _assume_utc(cls, value: dt.datetime) -> dt.datetime:
        # Timestamps are written in UTC; SQLite returns them without tzinfo.
        return value if value.tzinfo else value.replace(tzinfo=dt.UTC)


NonNegativeMoney = Annotated[
    Decimal, Field(ge=0, max_digits=12, decimal_places=2), AfterValidator(_to_cents)
]


class ExpenseFilter(BaseModel):
    start_date: dt.date | None = None
    end_date: dt.date | None = None
    category: Category | None = None
    min_amount: NonNegativeMoney | None = None
    max_amount: NonNegativeMoney | None = None
    limit: Annotated[int, Field(ge=1, le=500)] = 100

    @model_validator(mode="after")
    def _check_ranges(self) -> Self:
        if self.start_date and self.end_date and self.start_date > self.end_date:
            raise ValueError("start_date must be on or before end_date")
        if (
            self.min_amount is not None
            and self.max_amount is not None
            and self.min_amount > self.max_amount
        ):
            raise ValueError("min_amount must be less than or equal to max_amount")
        return self


class ExpenseList(BaseModel):
    items: list[ExpenseOut]
    count: int


_MONTH_PATTERN = r"^\d{4}-(0[1-9]|1[0-2])$"


def _check_month(value: str) -> str:
    value = value.strip()
    if not re.fullmatch(_MONTH_PATTERN, value):
        raise ValueError(f"expected format YYYY-MM (e.g. 2026-03), got {value!r}")
    return value


Month = Annotated[
    str,
    AfterValidator(_check_month),
    Field(
        description="Calendar month in YYYY-MM format, e.g. 2026-03.",
        examples=["2026-03"],
        json_schema_extra={"pattern": _MONTH_PATTERN},
    ),
]


class CurrencySummary(BaseModel):
    total: Decimal
    by_category: dict[Category, Decimal]


ShortText = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=200)]


class LineItemIn(BaseModel):
    description: ShortText
    quantity: Annotated[
        Decimal, Field(gt=0, max_digits=10, decimal_places=2), AfterValidator(_to_cents)
    ]
    unit_price: NonNegativeMoney


class LineItemOut(LineItemIn):
    line_total: Decimal


class InvoiceStatus(StrEnum):
    OPEN = "open"
    OVERDUE = "overdue"


class InvoiceStatusFilter(StrEnum):
    OPEN = "open"
    OVERDUE = "overdue"
    ALL = "all"


class InvoiceOut(BaseModel):
    id: int
    number: str
    client: str
    currency: str
    line_items: list[LineItemOut]
    total: Decimal
    issue_date: dt.date
    due_date: dt.date
    status: InvoiceStatus = Field(
        description="Derived from due_date: 'open' until the due date, 'overdue' after it."
    )


class InvoiceList(BaseModel):
    items: list[InvoiceOut]
    count: int


class MonthlySummary(BaseModel):
    month: str
    expense_count: int
    currencies: dict[str, CurrencySummary] = Field(
        description="Totals per currency. Amounts are never converted between currencies."
    )
