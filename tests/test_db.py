from __future__ import annotations

import datetime as dt
from decimal import Decimal
from pathlib import Path

import pytest
from sqlalchemy import select

from ledger_mcp.config import Settings
from ledger_mcp.db import Database
from ledger_mcp.models import Expense


def test_money_round_trips_exactly(db: Database) -> None:
    with db.session() as s:
        s.add(
            Expense(amount=Decimal("0.10"), currency="EUR", category="food", date=dt.date.today())
        )
        s.add(
            Expense(amount=Decimal("0.20"), currency="EUR", category="food", date=dt.date.today())
        )
    with db.session() as s:
        amounts = s.scalars(select(Expense.amount)).all()
    assert sum(amounts, Decimal(0)) == Decimal("0.30")
    assert all(isinstance(a, Decimal) for a in amounts)


def test_session_rolls_back_on_error(db: Database) -> None:
    def add_then_fail() -> None:
        with db.session() as s:
            s.add(Expense(amount=Decimal(1), currency="EUR", category="food", date=dt.date.today()))
            s.flush()
            raise RuntimeError("boom")

    with pytest.raises(RuntimeError):
        add_then_fail()
    with db.session() as s:
        assert s.scalars(select(Expense)).all() == []


def test_file_backed_sqlite(tmp_path: Path) -> None:
    database = Database(f"sqlite:///{(tmp_path / 'ledger.db').as_posix()}")
    with database.session() as s:
        assert s.scalars(select(Expense)).all() == []
    database.engine.dispose()


def test_settings_read_env(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("LEDGER_TRANSPORT", "http")
    monkeypatch.setenv("LEDGER_DEFAULT_CURRENCY", "usd")
    monkeypatch.setenv("LEDGER_AUTH_TOKEN", "secret")
    settings = Settings()
    assert settings.transport == "http"
    assert settings.default_currency == "USD"
    assert settings.auth_token is not None
    assert settings.auth_token.get_secret_value() == "secret"


def test_blank_auth_token_counts_as_unset(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("LEDGER_AUTH_TOKEN", "  ")
    assert Settings().auth_token is None
