from __future__ import annotations

import datetime as dt
from collections.abc import AsyncIterator, Iterator

import pytest
from fastmcp import Client, FastMCP

from ledger_mcp.db import Database
from ledger_mcp.server import create_server
from ledger_mcp.services import LedgerService

TODAY = dt.date(2026, 3, 15)


@pytest.fixture
def db() -> Iterator[Database]:
    database = Database("sqlite://")
    yield database
    database.engine.dispose()


@pytest.fixture
def service(db: Database) -> LedgerService:
    return LedgerService(db, today=lambda: TODAY)


@pytest.fixture
def mcp(db: Database) -> FastMCP:
    return create_server(db, today=lambda: TODAY)


@pytest.fixture
async def client(mcp: FastMCP) -> AsyncIterator[Client]:  # type: ignore[type-arg]
    async with Client(mcp) as c:
        yield c
