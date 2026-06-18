"""Structured logging and performance tracking for MCP tool calls."""

from __future__ import annotations

import functools
import inspect
import json
import logging
import os
import time
import traceback
from typing import Any, Callable, Dict, TypeVar

F = TypeVar("F", bound=Callable[..., Any])

LOG = logging.getLogger("normattiva.mcp")

_MAX_LOG_FIELD = 120
_MAX_TEXT_PREVIEW = 80


def setup_logging() -> None:
    """Configure stderr logging for Docker / VPS (`docker logs`)."""
    level_name = os.getenv("LOG_LEVEL", "INFO").upper()
    level = getattr(logging, level_name, logging.INFO)

    if not LOG.handlers:
        handler = logging.StreamHandler()
        handler.setFormatter(
            logging.Formatter(
                "%(asctime)s %(levelname)s [%(name)s] %(message)s",
                datefmt="%Y-%m-%d %H:%M:%S",
            )
        )
        LOG.addHandler(handler)

    LOG.setLevel(level)
    LOG.propagate = False

    # Search-layer breakdown logs (metadata vs FTS vs snippets).
    search_log = logging.getLogger("normattiva.search")
    if not search_log.handlers:
        search_log.addHandler(handler)
    search_log.setLevel(level)
    search_log.propagate = False


def _truncate(value: Any, limit: int = _MAX_LOG_FIELD) -> Any:
    if value is None or isinstance(value, (bool, int, float)):
        return value
    text = str(value)
    if len(text) <= limit:
        return text
    return f"{text[: limit - 1]}…"


def summarize_args(kwargs: Dict[str, Any]) -> Dict[str, Any]:
    """Compact, safe representation of tool arguments for logs."""
    summary: Dict[str, Any] = {}
    for key, value in kwargs.items():
        if key in {"testo", "body", "text"}:
            summary[key] = f"<{len(str(value))} chars>"
        elif key == "query" and isinstance(value, str):
            summary[key] = _truncate(value, 80)
        else:
            summary[key] = _truncate(value)
    return summary


def summarize_result(result: Any) -> Dict[str, Any]:
    """Compact summary of a tool return value."""
    if result is None:
        return {"type": "none"}

    if isinstance(result, list):
        if not result:
            return {"type": "list", "count": 0}
        first = result[0]
        if isinstance(first, dict) and first.get("error"):
            return {"type": "list", "count": len(result), "error": _truncate(first.get("error"), 80)}
        return {"type": "list", "count": len(result)}

    if isinstance(result, dict):
        if result.get("error"):
            return {"type": "dict", "error": _truncate(result.get("error"), 80)}
        preview: Dict[str, Any] = {"type": "dict", "keys": list(result.keys())[:8]}
        if "testo" in result:
            preview["testo_chars"] = len(str(result.get("testo") or ""))
        if "text" in result:
            preview["text_chars"] = len(str(result.get("text") or ""))
        if "total_markdown_files" in result:
            preview["total_markdown_files"] = result.get("total_markdown_files")
        if "search_index_ready" in result:
            preview["search_index_ready"] = result.get("search_index_ready")
        return preview

    return {"type": type(result).__name__, "value": _truncate(result)}


def log_startup(processed_dir: str) -> None:
    """Log corpus and search-index status when the MCP server starts."""
    from pathlib import Path

    from rag.search_index import FTSDatabase, SearchCatalog, load_manifest

    path = Path(processed_dir)
    manifest = load_manifest(path)
    collections = manifest.get("collections") or {}
    total_acts = manifest.get("total_acts")
    if total_acts is None and collections:
        total_acts = sum(c.get("act_count", 0) for c in collections.values())

    fts = FTSDatabase(path)
    search_meta = manifest.get("search_index") or {}

    LOG.info(
        "startup processed_dir=%s collections=%s total_acts=%s fts_ready=%s fts_acts=%s",
        path,
        len(collections),
        total_acts,
        fts.exists(),
        search_meta.get("acts_indexed"),
    )

    if not fts.exists():
        LOG.warning(
            "search index missing — title/URN search works; run "
            "`python -m ingestion.build_search_index` for body search"
        )

    try:
        catalog = SearchCatalog(path)
        t0 = time.perf_counter()
        catalog.ensure_loaded()
        load_ms = (time.perf_counter() - t0) * 1000
        LOG.info("catalog loaded acts=%s duration_ms=%.1f", catalog.act_count, load_ms)
    except Exception as exc:
        LOG.warning("catalog preload failed: %s", exc)


def log_tool_call(func: F) -> F:
    """Decorator: log tool name, args, duration, and result summary."""

    @functools.wraps(func)
    def wrapper(*args: Any, **kwargs: Any) -> Any:
        tool_name = func.__name__
        bound = inspect.signature(func).bind_partial(*args, **kwargs)
        bound.apply_defaults()
        arg_summary = summarize_args(dict(bound.arguments))
        LOG.info("tool_start name=%s args=%s", tool_name, json.dumps(arg_summary, ensure_ascii=False))

        t0 = time.perf_counter()
        try:
            result = func(*args, **kwargs)
        except Exception:
            duration_ms = (time.perf_counter() - t0) * 1000
            LOG.error(
                "tool_error name=%s duration_ms=%.1f\n%s",
                tool_name,
                duration_ms,
                traceback.format_exc(),
            )
            raise

        duration_ms = (time.perf_counter() - t0) * 1000
        result_summary = summarize_result(result)
        LOG.info(
            "tool_done name=%s duration_ms=%.1f result=%s",
            tool_name,
            duration_ms,
            json.dumps(result_summary, ensure_ascii=False),
        )
        return result

    return wrapper  # type: ignore[return-value]