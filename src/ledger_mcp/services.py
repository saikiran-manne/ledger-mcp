"""Business logic. Framework-free: takes validated values, returns Pydantic output models."""

from __future__ import annotations

import datetime as dt
from collections.abc import Callable
from decimal import Decimal

from ledger_mcp.db import Database
from ledger_mcp.errors import LedgerError
from ledger_mcp.models import Expense
from ledger_mcp.schemas import Category, ExpenseOut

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
