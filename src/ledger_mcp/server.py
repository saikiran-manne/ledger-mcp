"""FastMCP server: thin tool wrappers over ``LedgerService``."""

from __future__ import annotations

import datetime as dt
from typing import Annotated

from fastmcp import FastMCP
from pydantic import Field

from ledger_mcp.db import Database
from ledger_mcp.schemas import Category, CurrencyCode, ExpenseOut, PositiveMoney
from ledger_mcp.services import Clock, LedgerService

INSTRUCTIONS = (
    "Track personal expenses and client invoices. Amounts are decimals with at most two "
    "decimal places; dates use YYYY-MM-DD; currencies are ISO-4217 codes."
)


def create_server(db: Database, today: Clock = dt.date.today) -> FastMCP:
    service = LedgerService(db, today=today)
    mcp: FastMCP = FastMCP(name="ledger-mcp", instructions=INSTRUCTIONS, mask_error_details=True)

    @mcp.tool
    def add_expense(
        amount: PositiveMoney,
        currency: CurrencyCode,
        category: Category,
        date: Annotated[dt.date, Field(description="Date of the expense, YYYY-MM-DD.")],
        note: Annotated[str | None, Field(max_length=500, description="Optional note.")] = None,
    ) -> ExpenseOut:
        """Record a single expense."""
        return service.add_expense(amount, currency, category, date, note)

    return mcp
