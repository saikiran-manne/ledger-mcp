from __future__ import annotations

import datetime as dt
from collections.abc import Iterator

import pytest

from ledger_mcp.db import Database

TODAY = dt.date(2026, 3, 15)


@pytest.fixture
def db() -> Iterator[Database]:
    database = Database("sqlite://")
    yield database
    database.engine.dispose()
