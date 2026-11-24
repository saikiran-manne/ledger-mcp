from __future__ import annotations

from collections.abc import Iterator
from typing import Any

import pytest
from fastmcp import FastMCP
from starlette.testclient import TestClient

from ledger_mcp import __main__ as entry
from ledger_mcp.auth import BearerAuthMiddleware
from ledger_mcp.config import Settings
from ledger_mcp.server import create_http_app

TOKEN = "test-token-123"
INITIALIZE = {
    "jsonrpc": "2.0",
    "id": 1,
    "method": "initialize",
    "params": {
        "protocolVersion": "2025-06-18",
        "capabilities": {},
        "clientInfo": {"name": "pytest", "version": "0"},
    },
}
MCP_HEADERS = {"Accept": "application/json, text/event-stream"}


@pytest.fixture
def http(mcp: FastMCP) -> Iterator[TestClient]:
    with TestClient(create_http_app(mcp, TOKEN)) as client:
        yield client


def _post(http: TestClient, auth: str | None) -> Any:
    headers = MCP_HEADERS | ({"Authorization": auth} if auth is not None else {})
    return http.post("/mcp", json=INITIALIZE, headers=headers)


@pytest.mark.parametrize(
    "auth",
    [None, "", "Bearer", "Bearer wrong-token", f"Basic {TOKEN}", f"Bearer {TOKEN}x"],
)
def test_rejects_missing_or_bad_token(http: TestClient, auth: str | None) -> None:
    response = _post(http, auth)
    assert response.status_code == 401
    assert response.headers["www-authenticate"].startswith("Bearer")
    assert response.json()["error"] == "unauthorized"


@pytest.mark.parametrize("auth", [f"Bearer {TOKEN}", f"bearer {TOKEN}"])
def test_accepts_valid_token(http: TestClient, auth: str) -> None:
    response = _post(http, auth)
    assert response.status_code == 200
    assert "ledger-mcp" in response.text  # serverInfo.name in the initialize result


def test_empty_token_is_refused() -> None:
    with pytest.raises(ValueError, match="non-empty"):
        BearerAuthMiddleware(app=lambda *_: None, token="")  # type: ignore[arg-type,return-value]


class TestEntryPoint:
    def test_http_without_token_fails_closed(self) -> None:
        with pytest.raises(SystemExit, match="LEDGER_AUTH_TOKEN must be set"):
            entry.main(Settings(transport="http", auth_token=None, database_url="sqlite://"))

    def test_stdio_runs_server(self, monkeypatch: pytest.MonkeyPatch) -> None:
        calls: list[dict[str, Any]] = []
        monkeypatch.setattr(FastMCP, "run", lambda self, **kw: calls.append(kw))
        entry.main(Settings(transport="stdio", database_url="sqlite://"))
        assert calls == [{"transport": "stdio", "show_banner": False}]

    def test_http_runs_uvicorn(self, monkeypatch: pytest.MonkeyPatch) -> None:
        calls: list[dict[str, Any]] = []
        monkeypatch.setattr(entry.uvicorn, "run", lambda app, **kw: calls.append(kw))
        entry.main(
            Settings(
                transport="http",
                auth_token=TOKEN,  # type: ignore[arg-type]
                database_url="sqlite://",
                host="0.0.0.0",  # noqa: S104
                port=9000,
            )
        )
        assert calls == [{"host": "0.0.0.0", "port": 9000, "log_level": "info"}]  # noqa: S104
