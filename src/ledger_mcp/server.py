"""FastMCP server: thin tool wrappers over ``LedgerService``.

No ``from __future__ import annotations`` here: tool signatures are built inside a closure
and must be evaluated eagerly so FastMCP can derive their JSON schemas.
"""

import datetime as dt
from typing import Annotated

from fastmcp import FastMCP
from pydantic import Field
from starlette.applications import Starlette
from starlette.middleware import Middleware

from ledger_mcp.auth import BearerAuthMiddleware
from ledger_mcp.db import Database
from ledger_mcp.errors import ErrorMappingMiddleware
from ledger_mcp.schemas import (
    Category,
    CurrencyCode,
    ExpenseFilter,
    ExpenseList,
    ExpenseOut,
    InvoiceList,
    InvoiceOut,
    InvoiceStatusFilter,
    LineItemIn,
    Month,
    MonthlySummary,
    NonNegativeMoney,
    PositiveMoney,
    ShortText,
)
from ledger_mcp.services import Clock, LedgerService

INSTRUCTIONS = (
    "Track personal expenses and client invoices. Amounts are decimals with at most two "
    "decimal places; dates use YYYY-MM-DD; currencies are ISO-4217 codes."
)


def create_server(
    db: Database, *, today: Clock = dt.date.today, default_currency: str = "EUR"
) -> FastMCP:
    service = LedgerService(db, today=today)
    mcp: FastMCP = FastMCP(name="ledger-mcp", instructions=INSTRUCTIONS, mask_error_details=True)
    mcp.add_middleware(ErrorMappingMiddleware())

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

    @mcp.tool
    def create_invoice(
        client: Annotated[ShortText, Field(description="Client name.")],
        line_items: Annotated[list[LineItemIn], Field(min_length=1, max_length=50)],
        due_date: Annotated[dt.date, Field(description="YYYY-MM-DD, today or later.")],
        currency: Annotated[
            CurrencyCode | None, Field(description=f"Defaults to {default_currency}.")
        ] = None,
    ) -> InvoiceOut:
        """Create an invoice for a client.

        Each line total is quantity x unit_price, rounded half-up to cents.
        """
        return service.create_invoice(client, line_items, due_date, currency or default_currency)

    @mcp.tool
    def list_invoices(
        status: Annotated[
            InvoiceStatusFilter,
            Field(description="'open' (due today or later), 'overdue' (past due) or 'all'."),
        ] = InvoiceStatusFilter.ALL,
    ) -> InvoiceList:
        """List invoices by derived status, ordered by due date."""
        return service.list_invoices(status)

    return mcp


def create_http_app(mcp: FastMCP, token: str) -> Starlette:
    """Streamable-HTTP app at ``/mcp``, protected by a static bearer token."""
    app: Starlette = mcp.http_app(
        path="/mcp", middleware=[Middleware(BearerAuthMiddleware, token=token)]
    )
    return app
