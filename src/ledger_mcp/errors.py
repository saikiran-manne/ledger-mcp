"""Domain errors. Their messages are written to be shown to the model as they are."""

from __future__ import annotations


class LedgerError(Exception):
    """A business-rule violation with a safe, human-readable message."""
