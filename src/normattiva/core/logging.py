"""Request-scoped context for correlating search logs with MCP tool calls."""

from __future__ import annotations

from contextvars import ContextVar, Token
from typing import Optional

_call_id: ContextVar[Optional[str]] = ContextVar("mcp_call_id", default=None)


def set_call_id(call_id: Optional[str]) -> Token[Optional[str]]:
    return _call_id.set(call_id)


def reset_call_id(token: Token[Optional[str]]) -> None:
    _call_id.reset(token)


def get_call_id() -> Optional[str]:
    return _call_id.get()