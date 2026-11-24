from __future__ import annotations

import datetime as dt
from decimal import Decimal

from fastmcp import Client

from ledger_mcp.schemas import Category
from ledger_mcp.services import LedgerService


def _add(service: LedgerService, amount: str, currency: str, cat: Category, day: dt.date) -> None:
    service.add_expense(Decimal(amount), currency, cat, day)


def test_empty_month(service: LedgerService) -> None:
    summary = service.monthly_summary("2026-01")
    assert summary.month == "2026-01"
    assert summary.expense_count == 0
    assert summary.currencies == {}


def test_totals_by_category(service: LedgerService) -> None:
    _add(service, "10.10", "EUR", Category.FOOD, dt.date(2026, 2, 3))
    _add(service, "0.20", "EUR", Category.FOOD, dt.date(2026, 2, 4))
    _add(service, "30.00", "EUR", Category.TRAVEL, dt.date(2026, 2, 5))
    summary = service.monthly_summary("2026-02")
    eur = summary.currencies["EUR"]
    assert eur.by_category == {Category.FOOD: Decimal("10.30"), Category.TRAVEL: Decimal("30.00")}
    assert eur.total == Decimal("40.30")
    assert summary.expense_count == 3


def test_mixed_currencies_are_kept_apart(service: LedgerService) -> None:
    _add(service, "12.00", "EUR", Category.FOOD, dt.date(2026, 3, 1))
    _add(service, "50.00", "USD", Category.SOFTWARE, dt.date(2026, 3, 2))
    _add(service, "8.00", "USD", Category.FOOD, dt.date(2026, 3, 3))
    summary = service.monthly_summary("2026-03")
    assert list(summary.currencies) == ["EUR", "USD"]
    assert summary.currencies["EUR"].total == Decimal("12.00")
    assert summary.currencies["USD"].total == Decimal("58.00")
    assert summary.currencies["USD"].by_category[Category.FOOD] == Decimal("8.00")


def test_month_boundaries_are_respected(service: LedgerService) -> None:
    _add(service, "1.00", "EUR", Category.OTHER, dt.date(2026, 1, 31))
    _add(service, "2.00", "EUR", Category.OTHER, dt.date(2026, 2, 1))
    _add(service, "3.00", "EUR", Category.OTHER, dt.date(2026, 2, 28))
    _add(service, "4.00", "EUR", Category.OTHER, dt.date(2026, 3, 1))
    assert service.monthly_summary("2026-02").currencies["EUR"].total == Decimal("5.00")


def test_leap_year_february_includes_29th(service: LedgerService) -> None:
    _add(service, "7.00", "EUR", Category.OTHER, dt.date(2024, 2, 29))
    summary = service.monthly_summary("2024-02")
    assert summary.currencies["EUR"].total == Decimal("7.00")


async def test_via_mcp_client(client: Client) -> None:  # type: ignore[type-arg]
    await client.call_tool(
        "add_expense",
        {"amount": "4.50", "currency": "GBP", "category": "transport", "date": "2026-03-10"},
    )
    result = await client.call_tool("monthly_summary", {"month": "2026-03"})
    data = result.structured_content
    assert data is not None
    assert data["currencies"]["GBP"] == {"total": "4.50", "by_category": {"transport": "4.50"}}
