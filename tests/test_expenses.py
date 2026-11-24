from __future__ import annotations

import datetime as dt
from decimal import Decimal
from typing import Any

import pytest
from fastmcp import Client
from pydantic import ValidationError

from ledger_mcp.errors import LedgerError
from ledger_mcp.schemas import Category, ExpenseFilter, ExpenseList
from ledger_mcp.services import LedgerService
from tests.conftest import TODAY


def _add(service: LedgerService, **overrides: Any) -> Any:
    values: dict[str, Any] = {
        "amount": Decimal("12.50"),
        "currency": "EUR",
        "category": Category.FOOD,
        "date": TODAY,
        "note": "lunch",
    }
    values.update(overrides)
    return service.add_expense(**values)


class TestAddExpense:
    def test_returns_saved_expense(self, service: LedgerService) -> None:
        expense = _add(service)
        assert expense.id == 1
        assert expense.amount == Decimal("12.50")
        assert expense.category is Category.FOOD
        assert expense.note == "lunch"

    def test_blank_note_is_stored_as_none(self, service: LedgerService) -> None:
        assert _add(service, note="   ").note is None

    def test_rejects_future_date(self, service: LedgerService) -> None:
        with pytest.raises(LedgerError, match="in the future"):
            _add(service, date=TODAY + dt.timedelta(days=1))

    def test_accepts_today(self, service: LedgerService) -> None:
        assert _add(service, date=TODAY).date == TODAY

    async def test_via_mcp_client(self, client: Client) -> None:  # type: ignore[type-arg]
        result = await client.call_tool(
            "add_expense",
            {"amount": "9.99", "currency": "usd", "category": "software", "date": "2026-03-01"},
        )
        data = result.structured_content
        assert data is not None
        assert data["amount"] == "9.99"
        assert data["currency"] == "USD"
        assert data["category"] == "software"
        assert data["note"] is None

    async def test_write_and_read_return_identical_expense(
        self,
        client: Client,  # type: ignore[type-arg]
    ) -> None:
        args = {"amount": 49, "currency": "USD", "category": "software", "date": "2026-03-02"}
        added = (await client.call_tool("add_expense", args)).structured_content
        listed = (await client.call_tool("list_expenses", {})).structured_content
        assert added is not None
        assert listed is not None
        assert listed["items"] == [added]
        assert added["amount"] == "49.00"
        assert added["created_at"].endswith("Z")

    async def test_tool_schema_is_typed(self, client: Client) -> None:  # type: ignore[type-arg]
        tools = {t.name: t for t in await client.list_tools()}
        schema = tools["add_expense"].inputSchema
        assert set(schema["required"]) == {"amount", "currency", "category", "date"}
        assert tools["add_expense"].outputSchema is not None


@pytest.fixture
def seeded(service: LedgerService) -> LedgerService:
    _add(service, amount=Decimal("5.00"), category=Category.FOOD, date=dt.date(2026, 1, 10))
    _add(service, amount=Decimal("40.00"), category=Category.TRAVEL, date=dt.date(2026, 2, 1))
    _add(service, amount=Decimal("15.00"), category=Category.FOOD, date=dt.date(2026, 2, 28))
    _add(service, amount=Decimal("99.99"), category=Category.SOFTWARE, date=dt.date(2026, 3, 1))
    return service


def _amounts(result: ExpenseList) -> list[Decimal]:
    return [e.amount for e in result.items]


class TestListExpenses:
    def test_empty_database(self, service: LedgerService) -> None:
        result = service.list_expenses(ExpenseFilter())
        assert result.items == []
        assert result.count == 0

    def test_no_filters_returns_newest_first(self, seeded: LedgerService) -> None:
        result = seeded.list_expenses(ExpenseFilter())
        assert _amounts(result) == [
            Decimal("99.99"),
            Decimal("15.00"),
            Decimal("40.00"),
            Decimal("5.00"),
        ]
        assert result.count == 4

    def test_date_range_is_inclusive(self, seeded: LedgerService) -> None:
        f = ExpenseFilter(start_date=dt.date(2026, 2, 1), end_date=dt.date(2026, 2, 28))
        assert _amounts(seeded.list_expenses(f)) == [Decimal("15.00"), Decimal("40.00")]

    def test_category(self, seeded: LedgerService) -> None:
        f = ExpenseFilter(category=Category.FOOD)
        assert _amounts(seeded.list_expenses(f)) == [Decimal("15.00"), Decimal("5.00")]

    def test_amount_bounds_are_inclusive(self, seeded: LedgerService) -> None:
        f = ExpenseFilter(min_amount=Decimal("15.00"), max_amount=Decimal("40.00"))
        assert _amounts(seeded.list_expenses(f)) == [Decimal("15.00"), Decimal("40.00")]

    def test_min_equals_max(self, seeded: LedgerService) -> None:
        f = ExpenseFilter(min_amount=Decimal("99.99"), max_amount=Decimal("99.99"))
        assert _amounts(seeded.list_expenses(f)) == [Decimal("99.99")]

    def test_combined_filters(self, seeded: LedgerService) -> None:
        f = ExpenseFilter(category=Category.FOOD, min_amount=Decimal("10"))
        assert _amounts(seeded.list_expenses(f)) == [Decimal("15.00")]

    def test_limit(self, seeded: LedgerService) -> None:
        assert seeded.list_expenses(ExpenseFilter(limit=2)).count == 2

    def test_rejects_inverted_date_range(self) -> None:
        with pytest.raises(ValidationError, match="start_date must be on or before end_date"):
            ExpenseFilter(start_date=dt.date(2026, 2, 2), end_date=dt.date(2026, 2, 1))

    def test_rejects_inverted_amount_range(self) -> None:
        with pytest.raises(ValidationError, match="min_amount must be less than or equal"):
            ExpenseFilter(min_amount=Decimal(10), max_amount=Decimal(1))

    async def test_via_mcp_client(self, client: Client) -> None:  # type: ignore[type-arg]
        await client.call_tool(
            "add_expense",
            {"amount": 3, "currency": "EUR", "category": "food", "date": "2026-03-02"},
        )
        result = await client.call_tool("list_expenses", {"category": "food"})
        data = result.structured_content
        assert data is not None
        assert data["count"] == 1
        assert data["items"][0]["amount"] == "3.00"
