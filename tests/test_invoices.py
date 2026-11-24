from __future__ import annotations

import datetime as dt
from decimal import Decimal

import pytest
from fastmcp import Client
from pydantic import ValidationError

from ledger_mcp.errors import LedgerError
from ledger_mcp.schemas import InvoiceOut, InvoiceStatus, LineItemIn
from ledger_mcp.services import LedgerService
from tests.conftest import TODAY


def _item(desc: str = "Design work", qty: str = "1", price: str = "100.00") -> LineItemIn:
    return LineItemIn(description=desc, quantity=Decimal(qty), unit_price=Decimal(price))


def _create(
    service: LedgerService,
    items: list[LineItemIn] | None = None,
    due: dt.date = TODAY + dt.timedelta(days=30),
    client: str = "Acme Studio",
) -> InvoiceOut:
    return service.create_invoice(client, items or [_item()], due, "EUR")


class TestCreateInvoice:
    def test_totals_and_metadata(self, service: LedgerService) -> None:
        inv = _create(service, [_item(qty="10", price="80.00"), _item("Hosting", "1", "15.50")])
        assert inv.number == "INV-0001"
        assert inv.client == "Acme Studio"
        assert inv.issue_date == TODAY
        assert [li.line_total for li in inv.line_items] == [Decimal("800.00"), Decimal("15.50")]
        assert inv.total == Decimal("815.50")
        assert inv.status is InvoiceStatus.OPEN

    def test_line_items_keep_their_order(self, service: LedgerService) -> None:
        inv = _create(service, [_item("b"), _item("a"), _item("c")])
        assert [li.description for li in inv.line_items] == ["b", "a", "c"]

    def test_line_total_rounds_half_up(self, service: LedgerService) -> None:
        inv = _create(service, [_item(qty="0.33", price="0.15")])  # 0.0495 -> 0.05
        assert inv.line_items[0].line_total == Decimal("0.05")

    def test_free_line_item_is_allowed(self, service: LedgerService) -> None:
        assert _create(service, [_item(price="0")]).total == Decimal("0.00")

    def test_numbers_are_sequential(self, service: LedgerService) -> None:
        assert [_create(service).number for _ in range(3)] == ["INV-0001", "INV-0002", "INV-0003"]

    def test_due_today_is_allowed(self, service: LedgerService) -> None:
        assert _create(service, due=TODAY).status is InvoiceStatus.OPEN

    def test_rejects_due_date_in_the_past(self, service: LedgerService) -> None:
        with pytest.raises(LedgerError, match="before today"):
            _create(service, due=TODAY - dt.timedelta(days=1))

    @pytest.mark.parametrize(
        ("field", "value"),
        [("description", "   "), ("quantity", "0"), ("unit_price", "-1"), ("quantity", "1.234")],
    )
    def test_line_item_validation(self, field: str, value: str) -> None:
        data = {"description": "x", "quantity": "1", "unit_price": "1"} | {field: value}
        with pytest.raises(ValidationError):
            LineItemIn.model_validate(data)

    async def test_via_mcp_client_uses_default_currency(
        self,
        client: Client,  # type: ignore[type-arg]
    ) -> None:
        result = await client.call_tool(
            "create_invoice",
            {
                "client": "  Acme Studio  ",
                "line_items": [{"description": "Design", "quantity": 10, "unit_price": "80"}],
                "due_date": "2026-04-14",
            },
        )
        data = result.structured_content
        assert data is not None
        assert data["client"] == "Acme Studio"
        assert data["currency"] == "EUR"
        assert data["total"] == "800.00"
        assert data["status"] == "open"
