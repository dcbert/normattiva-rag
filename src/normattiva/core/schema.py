"""Unified MCP response envelope and timing helpers."""

from __future__ import annotations

import time
from contextlib import contextmanager
from typing import Any, Dict, Generator, Optional

RESPONSE_VERSION = "2.0"


def wrap_response(
    tool: str,
    data: Any,
    *,
    duration_ms: Optional[float] = None,
    error: Optional[str] = None,
) -> Dict[str, Any]:
    """Wrap a tool result in a consistent envelope for MCP clients."""
    meta: Dict[str, Any] = {"tool": tool, "version": RESPONSE_VERSION}
    if duration_ms is not None:
        meta["duration_ms"] = round(duration_ms, 1)

    return {
        "ok": error is None,
        "meta": meta,
        "data": data if error is None else None,
        "error": error,
    }


class ToolTimer:
    """Context manager that records elapsed milliseconds for wrap_response."""

    def __init__(self) -> None:
        self.duration_ms: float = 0.0
        self._t0: float = 0.0

    def __enter__(self) -> "ToolTimer":
        self._t0 = time.perf_counter()
        return self

    def __exit__(self, *args: object) -> None:
        self.duration_ms = (time.perf_counter() - self._t0) * 1000


@contextmanager
def timed_tool() -> Generator[ToolTimer, None, None]:
    timer = ToolTimer()
    with timer:
        yield timer