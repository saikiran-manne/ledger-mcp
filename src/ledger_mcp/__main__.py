"""Entry point: ``ledger-mcp`` or ``python -m ledger_mcp``."""

from __future__ import annotations

import logging
import sys

import uvicorn

from ledger_mcp.config import Settings, get_settings
from ledger_mcp.db import Database
from ledger_mcp.server import create_http_app, create_server


def main(settings: Settings | None = None) -> None:
    settings = settings or get_settings()
    # stdout carries the MCP protocol in stdio mode, so logs always go to stderr.
    logging.basicConfig(level=logging.INFO, stream=sys.stderr, format="%(levelname)s %(message)s")

    if settings.transport == "http" and settings.auth_token is None:
        sys.exit("LEDGER_AUTH_TOKEN must be set when LEDGER_TRANSPORT=http.")

    db = Database(settings.database_url)
    mcp = create_server(db, default_currency=settings.default_currency)

    if settings.transport == "stdio":
        mcp.run(transport="stdio", show_banner=False)
        return

    assert settings.auth_token is not None
    app = create_http_app(mcp, settings.auth_token.get_secret_value())
    uvicorn.run(app, host=settings.host, port=settings.port, log_level="info")


if __name__ == "__main__":  # pragma: no cover
    main()
