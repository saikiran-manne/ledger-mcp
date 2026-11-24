"""FastMCP server: thin tool wrappers over ``LedgerService``."""

from __future__ import annotations

import datetime as dt
from typing import Annotated

from fastmcp import FastMCP
from pydantic import Field

from ledger_mcp.db import Database
from ledger_mcp.schemas import (
    Category,
    CurrencyCode,
    ExpenseFilter,
    ExpenseList,
    ExpenseOut,
    Month,
    MonthlySummary,
    NonNegativeMoney,
    PositiveMoney,
)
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

    @mcp.tool
    def list_expenses(
        start_date: Annotated[dt.date | None, Field(description="Inclusive, YYYY-MM-DD.")] = None,
        end_date: Annotated[dt.date | None, Field(description="Inclusive, YYYY-MM-DD.")] = None,
        category: Category | None = None,
        min_amount: Annotated[NonNegativeMoney | None, Field(description="Inclusive.")] = None,
        max_amount: Annotated[NonNegativeMoney | None, Field(description="Inclusive.")] = None,
        limit: Annotated[int, Field(ge=1, le=500, description="Max rows returned.")] = 100,
    ) -> ExpenseList:
        """List expenses, newest first, optionally filtered by date range, category and amount.

        Amount filters compare the raw amount and do not convert between currencies.
        """
        filters = ExpenseFilter(
            start_date=start_date,
            end_date=end_date,
            category=category,
            min_amount=min_amount,
            max_amount=max_amount,
            limit=limit,
        )
        return service.list_expenses(filters)

    @mcp.tool
    def monthly_summary(month: Month) -> MonthlySummary:
        """Total spending for one calendar month, broken down by category within each currency."""
        return service.monthly_summary(month)

    return mcp
