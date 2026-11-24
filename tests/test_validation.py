"""Every tool rejects bad input with a clean message: no tracebacks, reprs or doc links."""

from __future__ import annotations

import logging
from typing import Any

import pytest
from fastmcp import Client, FastMCP
from pydantic import BaseModel, ValidationError, field_validator

from ledger_mcp.errors import format_validation_error

FORBIDDEN = ("Traceback", 'File "', "pydantic.dev", "input_value", "input_type", "[type=")

VALID_EXPENSE = {"amount": "1.00", "currency": "EUR", "category": "food", "date": "2026-03-01"}
VALID_INVOICE = {
    "client": "Acme Studio",
    "line_items": [{"description": "Work", "quantity": 1, "unit_price": "10"}],
    "due_date": "2026-04-01",
}


async def _error(client: Client, tool: str, args: dict[str, Any]) -> str:  # type: ignore[type-arg]
    result = await client.call_tool(tool, args, raise_on_error=False)
    assert result.is_error, f"{tool} unexpectedly succeeded with {args}"
    text: str = result.content[0].text  # type: ignore[union-attr]
    for marker in FORBIDDEN:
        assert marker not in text, f"leaked {marker!r} in: {text}"
    return text


CASES: list[tuple[str, dict[str, Any], str]] = [
    # add_expense
    ("add_expense", VALID_EXPENSE | {"amount": 0}, "amount: Input should be greater than 0"),
    ("add_expense", VALID_EXPENSE | {"amount": "-5"}, "amount: Input should be greater than 0"),
    ("add_expense", VALID_EXPENSE | {"amount": "1.234"}, "amount: Decimal input should have no more than 2 decimal places"),
    ("add_expense", VALID_EXPENSE | {"amount": "abc"}, "amount: Input should be a valid decimal"),
    ("add_expense", VALID_EXPENSE | {"currency": "XYZ"}, "currency: unsupported currency 'XYZ'"),
    ("add_expense", VALID_EXPENSE | {"currency": "EURO"}, "currency: unsupported currency 'EURO'"),
    ("add_expense", VALID_EXPENSE | {"category": "snacks"}, "category: Input should be 'food'"),
    ("add_expense", VALID_EXPENSE | {"date": "01/03/2026"}, "date: Input should be a valid date"),
    ("add_expense", VALID_EXPENSE | {"date": "2026-03-16"}, "date: 2026-03-16 is in the future"),
    ("add_expense", VALID_EXPENSE | {"note": "x" * 501}, "note: String should have at most 500 characters"),
    ("add_expense", {"amount": "1"}, "currency: Missing required argument"),
    # list_expenses
    ("list_expenses", {"start_date": "2026-03-02", "end_date": "2026-03-01"}, "start_date must be on or before end_date"),
    ("list_expenses", {"min_amount": 10, "max_amount": 1}, "min_amount must be less than or equal to max_amount"),
    ("list_expenses", {"min_amount": -1}, "min_amount: Input should be greater than or equal to 0"),
    ("list_expenses", {"limit": 0}, "limit: Input should be greater than or equal to 1"),
    ("list_expenses", {"limit": 501}, "limit: Input should be less than or equal to 500"),
    # monthly_summary
    ("monthly_summary", {"month": "2026-13"}, "month: expected format YYYY-MM"),
    ("monthly_summary", {"month": "March"}, "month: expected format YYYY-MM"),
    ("monthly_summary", {}, "month: Missing required argument"),
    # create_invoice
    ("create_invoice", VALID_INVOICE | {"client": "  "}, "client: String should have at least 1 character"),
    ("create_invoice", VALID_INVOICE | {"line_items": []}, "line_items: List should have at least 1 item"),
    ("create_invoice", VALID_INVOICE | {"line_items": [{"description": "x", "quantity": 0, "unit_price": 1}]}, "line_items.0.quantity: Input should be greater than 0"),
    ("create_invoice", VALID_INVOICE | {"line_items": [{"description": "x", "quantity": 1}]}, "line_items.0.unit_price: Field required"),
    ("create_invoice", VALID_INVOICE | {"due_date": "2026-03-14"}, "due_date: 2026-03-14 is before today"),
    ("create_invoice", VALID_INVOICE | {"currency": "abc"}, "currency: unsupported currency 'ABC'"),
    # list_invoices
    ("list_invoices", {"status": "paid"}, "status: Input should be 'open', 'overdue' or 'all'"),
]  # fmt: skip


@pytest.mark.parametrize(("tool", "args", "expected"), CASES)
async def test_invalid_input_gives_clean_message(
    client: Client,  # type: ignore[type-arg]
    tool: str,
    args: dict[str, Any],
    expected: str,
) -> None:
    text = await _error(client, tool, args)
    assert expected in text, text


async def test_every_tool_has_validation_cases(client: Client) -> None:  # type: ignore[type-arg]
    tools = {t.name for t in await client.list_tools()}
    assert tools == {case[0] for case in CASES}


async def test_unexpected_error_is_masked(
    mcp: FastMCP,
    client: Client,  # type: ignore[type-arg]
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from ledger_mcp.services import LedgerService

    def boom(*_: object, **__: object) -> None:
        raise RuntimeError("secret connection string postgres://user:pw@host")

    monkeypatch.setattr(LedgerService, "monthly_summary", boom)
    text = await _error(client, "monthly_summary", {"month": "2026-03"})
    assert text == "Internal error while running 'monthly_summary'; see server logs."
    assert "secret" not in text


async def test_domain_errors_do_not_log_tracebacks(
    client: Client,  # type: ignore[type-arg]
    caplog: pytest.LogCaptureFixture,
) -> None:
    args = VALID_EXPENSE | {"date": "2030-01-01"}
    with caplog.at_level(logging.ERROR):
        await _error(client, "add_expense", args)
    assert not [r for r in caplog.records if r.exc_info]


async def test_unexpected_errors_are_still_logged(
    client: Client,  # type: ignore[type-arg]
    caplog: pytest.LogCaptureFixture,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from ledger_mcp.services import LedgerService

    def boom(*_: object, **__: object) -> None:
        raise RuntimeError("kaput")

    monkeypatch.setattr(LedgerService, "list_invoices", boom)
    with caplog.at_level(logging.ERROR):
        await _error(client, "list_invoices", {})
    assert any(r.exc_info and isinstance(r.exc_info[1], RuntimeError) for r in caplog.records)


def test_format_caps_number_of_errors() -> None:
    class Many(BaseModel):
        a: int
        b: int
        c: int
        d: int
        e: int
        f: int
        g: int

    with pytest.raises(ValidationError) as info:
        Many.model_validate({})
    assert format_validation_error(info.value).endswith("(and 2 more)")


def test_format_model_level_error_has_no_location() -> None:
    class M(BaseModel):
        x: int

        @field_validator("x")
        @classmethod
        def _v(cls, v: int) -> int:
            raise ValueError("bad x")

    with pytest.raises(ValidationError) as info:
        M(x=1)
    assert format_validation_error(info.value) == "Invalid input: x: bad x"
