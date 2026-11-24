from __future__ import annotations

import datetime as dt
from decimal import Decimal

import pytest
from fastmcp import Client
from pydantic import ValidationError

from ledger_mcp.db import Database
from ledger_mcp.errors import LedgerError
from ledger_mcp.schemas import InvoiceOut, InvoiceStatus, InvoiceStatusFilter, LineItemIn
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


class TestListInvoices:
    @pytest.fixture
    def clock(self) -> list[dt.date]:
        return [TODAY]

    @pytest.fixture
    def timed(self, db: Database, clock: list[dt.date]) -> LedgerService:
        return LedgerService(db, today=lambda: clock[0])

    def test_empty(self, service: LedgerService) -> None:
        result = service.list_invoices()
        assert (result.items, result.count) == ([], 0)

    def test_status_is_derived_from_due_date(
        self, timed: LedgerService, clock: list[dt.date]
    ) -> None:
        due_yesterday = _create(timed, due=TODAY, client="Due yesterday")
        due_today = _create(timed, due=TODAY + dt.timedelta(days=1), client="Due today")
        due_later = _create(timed, due=TODAY + dt.timedelta(days=10), client="Due later")
        clock[0] = TODAY + dt.timedelta(days=1)  # time passes

        def numbers(status: InvoiceStatusFilter) -> list[str]:
            return [i.number for i in timed.list_invoices(status).items]

        assert numbers(InvoiceStatusFilter.OVERDUE) == [due_yesterday.number]
        assert numbers(InvoiceStatusFilter.OPEN) == [due_today.number, due_later.number]
        assert numbers(InvoiceStatusFilter.ALL) == [
            due_yesterday.number,
            due_today.number,
            due_later.number,
        ]
        statuses = {i.client: i.status for i in timed.list_invoices().items}
        assert statuses == {
            "Due yesterday": InvoiceStatus.OVERDUE,
            "Due today": InvoiceStatus.OPEN,
            "Due later": InvoiceStatus.OPEN,
        }

    def test_line_items_are_loaded(self, service: LedgerService) -> None:
        _create(service, [_item("a"), _item("b")])
        listed = service.list_invoices().items[0]
        assert [li.description for li in listed.line_items] == ["a", "b"]
        assert listed.total == Decimal("200.00")

    async def test_via_mcp_client(self, client: Client) -> None:  # type: ignore[type-arg]
        result = await client.call_tool("list_invoices", {"status": "overdue"})
        assert result.structured_content == {"items": [], "count": 0}


async def test_create_and_list_return_identical_invoice(
    client: Client,  # type: ignore[type-arg]
) -> None:
    args = {
        "client": "Acme Studio",
        "line_items": [{"description": "Design", "quantity": 10, "unit_price": 80}],
        "due_date": "2026-04-14",
    }
    created = (await client.call_tool("create_invoice", args)).structured_content
    listed = (await client.call_tool("list_invoices", {})).structured_content
    assert created is not None
    assert listed is not None
    assert listed["items"] == [created]
    assert created["line_items"][0]["quantity"] == "10.00"
    assert created["line_items"][0]["unit_price"] == "80.00"
