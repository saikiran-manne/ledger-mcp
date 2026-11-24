from __future__ import annotations

import datetime as dt
from decimal import Decimal
from typing import Any

import pytest
from fastmcp import Client

from ledger_mcp.errors import LedgerError
from ledger_mcp.schemas import Category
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

    async def test_tool_schema_is_typed(self, client: Client) -> None:  # type: ignore[type-arg]
        tools = {t.name: t for t in await client.list_tools()}
        schema = tools["add_expense"].inputSchema
        assert set(schema["required"]) == {"amount", "currency", "category", "date"}
        assert tools["add_expense"].outputSchema is not None
