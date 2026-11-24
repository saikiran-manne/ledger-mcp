"""Business logic. Framework-free: takes validated values, returns Pydantic output models."""

from __future__ import annotations

import calendar
import datetime as dt
from collections import defaultdict
from collections.abc import Callable
from decimal import Decimal

from sqlalchemy import select

from ledger_mcp.db import Database
from ledger_mcp.errors import LedgerError
from ledger_mcp.models import Expense
from ledger_mcp.schemas import (
    Category,
    CurrencySummary,
    ExpenseFilter,
    ExpenseList,
    ExpenseOut,
    MonthlySummary,
)

Clock = Callable[[], dt.date]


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
