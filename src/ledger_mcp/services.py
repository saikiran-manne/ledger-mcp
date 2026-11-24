"""Business logic. Framework-free: takes validated values, returns Pydantic output models."""

from __future__ import annotations

import calendar
import datetime as dt
from collections import defaultdict
from collections.abc import Callable
from decimal import ROUND_HALF_UP, Decimal

from sqlalchemy import select
from sqlalchemy.orm import selectinload

from ledger_mcp.db import Database
from ledger_mcp.models import Expense, Invoice, InvoiceLineItem
from ledger_mcp.schemas import (
    Category,
    CurrencySummary,
    ExpenseFilter,
    ExpenseList,
    ExpenseOut,
    InvoiceList,
    InvoiceOut,
    InvoiceStatus,
    InvoiceStatusFilter,
    LineItemIn,
    LineItemOut,
    MonthlySummary,
)

Clock = Callable[[], dt.date]
CENT = Decimal("0.01")


class LedgerError(Exception):
    """A business-rule violation. The message is safe to show to the model as is."""


class LedgerService:
    def __init__(self, db: Database, today: Clock = dt.date.today) -> None:
        self._db = db
        self._today = today

    def add_expense(
        self,
        amount: Decimal,
        currency: str,
        category: Category,
        date: dt.date,
        note: str | None = None,
    ) -> ExpenseOut:
        if date > self._today():
            raise LedgerError(f"date: {date.isoformat()} is in the future")
        expense = Expense(
            amount=amount,
            currency=currency,
            category=category.value,
            date=date,
            note=(note.strip() or None) if note else None,
        )
        with self._db.session() as session:
            session.add(expense)
            session.flush()
            return ExpenseOut.model_validate(expense)

    def list_expenses(self, filters: ExpenseFilter) -> ExpenseList:
        stmt = select(Expense)
        if filters.start_date is not None:
            stmt = stmt.where(Expense.date >= filters.start_date)
        if filters.end_date is not None:
            stmt = stmt.where(Expense.date <= filters.end_date)
        if filters.category is not None:
            stmt = stmt.where(Expense.category == filters.category.value)
        if filters.min_amount is not None:
            stmt = stmt.where(Expense.amount >= filters.min_amount)
        if filters.max_amount is not None:
            stmt = stmt.where(Expense.amount <= filters.max_amount)
        stmt = stmt.order_by(Expense.date.desc(), Expense.id.desc()).limit(filters.limit)
        with self._db.session() as session:
            items = [ExpenseOut.model_validate(e) for e in session.scalars(stmt)]
        return ExpenseList(items=items, count=len(items))

    def monthly_summary(self, month: str) -> MonthlySummary:
        year, mon = (int(part) for part in month.split("-"))
        first = dt.date(year, mon, 1)
        last = dt.date(year, mon, calendar.monthrange(year, mon)[1])
        stmt = select(Expense.currency, Expense.category, Expense.amount).where(
            Expense.date >= first, Expense.date <= last
        )
        totals: dict[str, dict[Category, Decimal]] = defaultdict(lambda: defaultdict(Decimal))
        count = 0
        with self._db.session() as session:
            for currency, category, amount in session.execute(stmt):
                totals[currency][Category(category)] += amount
                count += 1
        currencies = {
            currency: CurrencySummary(
                total=sum(by_cat.values(), Decimal("0.00")),
                by_category=dict(sorted(by_cat.items())),
            )
            for currency, by_cat in sorted(totals.items())
        }
        return MonthlySummary(month=month, expense_count=count, currencies=currencies)

    # -- invoices ---------------------------------------------------------------------------

    def create_invoice(
        self,
        client: str,
        line_items: list[LineItemIn],
        due_date: dt.date,
        currency: str,
    ) -> InvoiceOut:
        today = self._today()
        if due_date < today:
            raise LedgerError(f"due_date: {due_date.isoformat()} is before today ({today})")
        invoice = Invoice(
            client=client,
            currency=currency,
            issue_date=today,
            due_date=due_date,
            line_items=[
                InvoiceLineItem(
                    position=i,
                    description=item.description,
                    quantity=item.quantity,
                    unit_price=item.unit_price,
                )
                for i, item in enumerate(line_items)
            ],
        )
        with self._db.session() as session:
            session.add(invoice)
            session.flush()
            invoice.number = f"INV-{invoice.id:04d}"
            session.flush()
            return self._invoice_out(invoice, today)

    def list_invoices(self, status: InvoiceStatusFilter = InvoiceStatusFilter.ALL) -> InvoiceList:
        today = self._today()
        stmt = select(Invoice).options(selectinload(Invoice.line_items))
        if status is InvoiceStatusFilter.OPEN:
            stmt = stmt.where(Invoice.due_date >= today)
        elif status is InvoiceStatusFilter.OVERDUE:
            stmt = stmt.where(Invoice.due_date < today)
        stmt = stmt.order_by(Invoice.due_date, Invoice.id)
        with self._db.session() as session:
            items = [self._invoice_out(inv, today) for inv in session.scalars(stmt)]
        return InvoiceList(items=items, count=len(items))

    @staticmethod
    def _invoice_out(invoice: Invoice, today: dt.date) -> InvoiceOut:
        items = [
            LineItemOut(
                description=li.description,
                quantity=li.quantity,
                unit_price=li.unit_price,
                line_total=(li.quantity * li.unit_price).quantize(CENT, rounding=ROUND_HALF_UP),
            )
            for li in invoice.line_items
        ]
        status = InvoiceStatus.OVERDUE if invoice.due_date < today else InvoiceStatus.OPEN
        return InvoiceOut(
            id=invoice.id,
            number=invoice.number or "",
            client=invoice.client,
            currency=invoice.currency,
            line_items=items,
            total=sum((li.line_total for li in items), Decimal("0.00")),
            issue_date=invoice.issue_date,
            due_date=invoice.due_date,
            status=status,
        )
