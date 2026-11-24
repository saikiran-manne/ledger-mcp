"""Error handling: every tool failure reaches the model as a short, readable message.

* ``pydantic.ValidationError`` (bad arguments) becomes ``"Invalid input: field: reason; ..."``.
* ``LedgerError`` (business-rule violation) becomes its own message.
* Anything else is logged server-side and becomes a generic "internal error" message.

The model never sees stack traces, input reprs or library documentation links.
"""

from __future__ import annotations

import logging
from typing import Any

from fastmcp.exceptions import ToolError
from fastmcp.server.middleware import Middleware, MiddlewareContext
from fastmcp.tools.tool import ToolResult
from mcp import types as mt
from pydantic import ValidationError

from ledger_mcp.services import LedgerError

__all__ = ["ErrorMappingMiddleware", "LedgerError", "format_validation_error"]

logger = logging.getLogger("ledger_mcp")

_MAX_ERRORS = 5
_FASTMCP_TOOL_LOGGER = "fastmcp.tools.tool_manager"


def format_validation_error(exc: ValidationError) -> str:
    """Turn a ValidationError into ``"Invalid input: a: reason; b.0.c: reason"``."""
    parts: list[str] = []
    for err in exc.errors(include_url=False, include_input=False):
        loc = ".".join(str(p) for p in err["loc"])
        msg = str(err["msg"]).removeprefix("Value error, ")
        text = f"{loc}: {msg}" if loc else msg
        if text not in parts:
            parts.append(text)
    extra = len(parts) - _MAX_ERRORS
    shown = "; ".join(parts[:_MAX_ERRORS])
    return f"Invalid input: {shown}" + (f" (and {extra} more)" if extra > 0 else "")


class _DropDomainErrorTracebacks(logging.Filter):
    """FastMCP logs a traceback for every exception a tool raises. Expected
    ``LedgerError``s are not bugs, so keep them out of the logs."""

    def filter(self, record: logging.LogRecord) -> bool:
        return not (record.exc_info and isinstance(record.exc_info[1], LedgerError))


class ErrorMappingMiddleware(Middleware):
    def __init__(self) -> None:
        logging.getLogger(_FASTMCP_TOOL_LOGGER).addFilter(_DropDomainErrorTracebacks())

    async def on_call_tool(
        self,
        context: MiddlewareContext[mt.CallToolRequestParams],
        call_next: Any,
    ) -> ToolResult:
        tool = context.message.name
        try:
            result: ToolResult = await call_next(context)
        except ValidationError as exc:
            raise ToolError(format_validation_error(exc)) from None
        except LedgerError as exc:
            raise ToolError(str(exc)) from None
        except ToolError as exc:
            cause = exc.__cause__
            if isinstance(cause, LedgerError):
                raise ToolError(str(cause)) from None
            if isinstance(cause, ValidationError):
                raise ToolError(format_validation_error(cause)) from None
            if cause is None:
                raise  # a ToolError raised on purpose; its message is already safe
            raise ToolError(f"Internal error while running {tool!r}; see server logs.") from None
        except Exception:
            logger.exception("Unhandled error in tool %r", tool)
            raise ToolError(f"Internal error while running {tool!r}; see server logs.") from None
        return result
