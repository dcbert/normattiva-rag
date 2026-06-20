"""Structured logging and performance tracking for MCP tool calls."""

from __future__ import annotations

import functools
import inspect
import itertools
import json
import logging
import os
import time
import traceback
from typing import Any, Callable, Dict, List, Mapping, Optional, TypeVar

from normattiva.core.logging import get_call_id, reset_call_id, set_call_id

F = TypeVar("F", bound=Callable[..., Any])

LOG = logging.getLogger("normattiva.mcp")

_MAX_LOG_FIELD = 120
_MAX_QUERY_PREVIEW = 100
_SLOW_TOOL_MS = float(os.getenv("MCP_SLOW_TOOL_MS", "500"))
_LOG_FORMAT = os.getenv("LOG_FORMAT", "text").strip().lower()

_call_counter = itertools.count(1)
_handler: Optional[logging.Handler] = None


def _next_call_id() -> str:
    return f"{next(_call_counter):04d}"


class _JsonLineFormatter(logging.Formatter):
    def format(self, record: logging.LogRecord) -> str:
        payload = {
            "ts": self.formatTime(record, datefmt="%Y-%m-%dT%H:%M:%SZ"),
            "level": record.levelname,
            "logger": record.name,
            "message": record.getMessage(),
        }
        if record.exc_info:
            payload["exception"] = self.formatException(record.exc_info)
        return json.dumps(payload, ensure_ascii=False)


def setup_logging() -> None:
    """Configure stderr logging for Docker / VPS (`docker logs`)."""
    global _handler
    level_name = os.getenv("LOG_LEVEL", "INFO").upper()
    level = getattr(logging, level_name, logging.INFO)

    if _handler is None:
        _handler = logging.StreamHandler()
        if _LOG_FORMAT == "json":
            _handler.setFormatter(_JsonLineFormatter())
        else:
            _handler.setFormatter(
                logging.Formatter(
                    "%(asctime)s %(levelname)-5s [%(name)s] %(message)s",
                    datefmt="%Y-%m-%d %H:%M:%S",
                )
            )

    for logger_name in ("normattiva.mcp", "normattiva.search"):
        logger = logging.getLogger(logger_name)
        if _handler not in logger.handlers:
            logger.addHandler(_handler)
        logger.setLevel(level)
        logger.propagate = False


def _truncate(value: Any, limit: int = _MAX_LOG_FIELD) -> str:
    if value is None:
        return "—"
    if isinstance(value, bool):
        return "true" if value else "false"
    if isinstance(value, (int, float)):
        return str(value)
    text = str(value)
    if len(text) <= limit:
        return text
    return f"{text[: limit - 1]}…"


def _format_value(value: Any) -> str:
    if value is None:
        return "—"
    if isinstance(value, bool):
        return "true" if value else "false"
    if isinstance(value, (int, float)):
        return str(value)
    if isinstance(value, list):
        if not value:
            return "[]"
        return json.dumps(value, ensure_ascii=False)
    if isinstance(value, dict):
        return json.dumps(value, ensure_ascii=False)
    text = str(value)
    if not text:
        return '""'
    if any(ch.isspace() for ch in text) or any(ch in '="' for ch in text):
        return json.dumps(text, ensure_ascii=False)
    return text


def _format_kv(pairs: Mapping[str, Any]) -> str:
    return " ".join(f"{key}={_format_value(value)}" for key, value in pairs.items())


def summarize_args(tool_name: str, kwargs: Dict[str, Any]) -> Dict[str, Any]:
    """Compact, safe representation of tool arguments for logs."""
    summary: Dict[str, Any] = {}
    for key, value in kwargs.items():
        if key in {"testo", "body", "text"}:
            summary[key] = f"<{len(str(value))} chars>"
        elif key == "query" and isinstance(value, str):
            summary[key] = _truncate(value, _MAX_QUERY_PREVIEW)
        elif key == "urn" and isinstance(value, str):
            summary[key] = _truncate(value, 80)
        else:
            summary[key] = _truncate(value)
    return summary


def _summarize_search_hits(results: List[Dict[str, Any]]) -> Dict[str, Any]:
    if not results:
        return {"hits": 0}
    if len(results) == 1 and results[0].get("error"):
        return {"hits": 0, "error": _truncate(results[0].get("error"), 80)}

    preview = []
    for hit in results[:3]:
        preview.append(
            _truncate(
                f"{hit.get('titolo') or hit.get('urn') or '?'} "
                f"(score={hit.get('score', '—')})",
                90,
            )
        )
    out: Dict[str, Any] = {"hits": len(results)}
    if results[0].get("score") is not None:
        out["top_score"] = results[0].get("score")
    if preview:
        out["top"] = "; ".join(preview)
    return out


def _summarize_law_doc(result: Dict[str, Any]) -> Dict[str, Any]:
    if result.get("error"):
        return {"error": _truncate(result.get("error"), 80)}
    summary = {
        "urn": _truncate(result.get("urn"), 60),
        "titolo": _truncate(result.get("titolo"), 70),
    }
    testo = result.get("testo") or result.get("text") or result.get("body")
    if testo:
        summary["text_chars"] = len(str(testo))
    return summary


def summarize_result(tool_name: str, result: Any) -> Dict[str, Any]:
    """Compact summary of a tool return value."""
    if result is None:
        return {"type": "none"}

    if isinstance(result, list):
        if not result:
            return {"type": "list", "hits": 0}
        if tool_name == "search_laws":
            return {"type": "list", **_summarize_search_hits(result)}
        first = result[0]
        if isinstance(first, dict) and first.get("error"):
            return {
                "type": "list",
                "hits": len(result),
                "error": _truncate(first.get("error"), 80),
            }
        if tool_name == "list_laws_in_collection" and isinstance(first, dict):
            return {
                "type": "list",
                "hits": len(result),
                "sample": _truncate(first.get("titolo") or first.get("urn"), 70),
            }
        return {"type": "list", "hits": len(result)}

    if isinstance(result, dict):
        if tool_name in {"get_law_by_urn", "get_article"}:
            return {"type": "dict", **_summarize_law_doc(result)}
        if result.get("error"):
            return {"type": "dict", "error": _truncate(result.get("error"), 80)}
        preview: Dict[str, Any] = {"type": "dict", "keys": ",".join(list(result.keys())[:8])}
        if "total_markdown_files" in result:
            preview["total_markdown_files"] = result.get("total_markdown_files")
        if "search_index_ready" in result:
            preview["search_index_ready"] = result.get("search_index_ready")
        if "collections_ingested" in result:
            preview["collections"] = result.get("collections_ingested")
        return preview

    return {"type": type(result).__name__, "value": _truncate(result)}


def _search_stats_for_log() -> Dict[str, Any]:
    try:
        from normattiva.core.search.engine import get_last_search_stats
    except ImportError:
        return {}

    stats = get_last_search_stats()
    if not stats:
        return {}

    fields: Dict[str, Any] = {
        "search_total_ms": stats.get("total_ms", "—"),
        "metadata_ms": stats.get("metadata_ms", "—"),
        "fts_ms": stats.get("fts_ms", "—"),
        "snippet_ms": stats.get("snippet_ms", "—"),
        "metadata_hits": stats.get("metadata_hits", "—"),
        "fts_hits": stats.get("fts_hits", "—"),
        "returned": stats.get("returned", "—"),
    }
    return fields


def log_startup(processed_dir: str) -> None:
    """Log corpus layout and search-index status when the MCP server starts."""
    from pathlib import Path

    from normattiva.core.search.engine import FTSDatabase, load_manifest

    path = Path(processed_dir)
    manifest = load_manifest(path)
    collections = manifest.get("collections") or {}
    total_acts = manifest.get("total_acts")
    if total_acts is None and collections:
        total_acts = sum(c.get("act_count", 0) for c in collections.values())

    fts = FTSDatabase(path)
    search_meta = manifest.get("search_index") or {}

    LOG.info(
        "startup %s",
        _format_kv({
            "processed_dir": path,
            "collections": len(collections),
            "total_acts": total_acts or 0,
            "fts_ready": fts.exists(),
            "fts_indexed": search_meta.get("acts_indexed") or "—",
            "log_format": _LOG_FORMAT,
            "slow_tool_ms": _SLOW_TOOL_MS,
        }),
    )

    if not fts.exists():
        LOG.warning(
            "search index missing — title/URN search only; "
            "run `python -m normattiva.ingestion.build_search_index` for body search"
        )


def log_warmup(warmup: Dict[str, Any]) -> None:
    """Log eager search-index warmup results."""
    fields: Dict[str, Any] = {
        "acts": warmup.get("acts", 0),
        "catalog_ms": warmup.get("catalog_ms", "—"),
        "fts_ms": warmup.get("fts_ms", "—"),
        "fts_ready": warmup.get("fts_available", False),
    }
    fts_error = warmup.get("fts_error")
    if fts_error:
        fields["fts_error"] = _truncate(fts_error, 80)
    LOG.info("warmup %s", _format_kv(fields))


def log_server_ready(
    *,
    transport: str,
    host: str,
    port: int,
    public_url: Optional[str],
    auth_enabled: bool,
) -> None:
    """Log transport endpoint details when the server is about to accept requests."""
    if transport == "stdio":
        LOG.info(
            "ready %s",
            _format_kv({
                "transport": transport,
                "tools": "search_laws,search_articles,list_articles,get_articles,"
                         "get_consolidated_article,get_law_by_urn,get_article,"
                         "get_act_metadata,resolve_legal_reference,get_related_norms,"
                         "find_amendments,list_collections,list_laws_in_collection,get_status",
            }),
        )
        return

    base = (public_url or f"http://{host}:{port}").rstrip("/")
    fields = {
        "transport": transport,
        "endpoint": f"{base}/mcp",
        "health": f"{base}/health",
        "auth": "bearer" if auth_enabled else "none",
    }
    if not auth_enabled:
        grok_cmd = f"grok mcp add --transport http normattiva {base}/mcp"
        fields["grok_cmd"] = grok_cmd
    LOG.info("ready %s", _format_kv(fields))


def log_http_request(
    *,
    method: str,
    path: str,
    status: int,
    duration_ms: float,
    client: Optional[str] = None,
) -> None:
    """Log a single HTTP request (health checks, MCP transport, etc.)."""
    fields: Dict[str, Any] = {
        "method": method,
        "path": path,
        "status": status,
        "duration_ms": f"{duration_ms:.1f}",
    }
    if client:
        fields["client"] = client
    call_id = get_call_id()
    if call_id:
        fields["id"] = call_id
    # Health probes hit this endpoint frequently in Docker; keep them at DEBUG.
    log_fn = LOG.debug if path == "/health" else LOG.info
    log_fn("http %s", _format_kv(fields))


def log_tool_call(func: F) -> F:
    """Decorator: log tool name, args, duration, and result summary."""

    @functools.wraps(func)
    def wrapper(*args: Any, **kwargs: Any) -> Any:
        tool_name = func.__name__
        call_id = _next_call_id()
        token = set_call_id(call_id)
        bound = inspect.signature(func).bind_partial(*args, **kwargs)
        bound.apply_defaults()
        arg_summary = summarize_args(tool_name, dict(bound.arguments))

        LOG.info(
            "tool_start id=%s name=%s %s",
            call_id,
            tool_name,
            _format_kv(arg_summary),
        )
        if LOG.isEnabledFor(logging.DEBUG):
            debug_args = summarize_args(tool_name, dict(bound.arguments))
            LOG.debug(
                "tool_args id=%s name=%s %s",
                call_id,
                tool_name,
                _format_kv(debug_args),
            )

        t0 = time.perf_counter()
        try:
            result = func(*args, **kwargs)
        except Exception:
            duration_ms = (time.perf_counter() - t0) * 1000
            LOG.error(
                "tool_error id=%s name=%s duration_ms=%.1f\n%s",
                call_id,
                tool_name,
                duration_ms,
                traceback.format_exc(),
            )
            raise
        finally:
            reset_call_id(token)

        duration_ms = (time.perf_counter() - t0) * 1000
        result_summary = summarize_result(tool_name, result)
        done_fields: Dict[str, Any] = {
            "duration_ms": f"{duration_ms:.1f}",
            **result_summary,
        }
        if tool_name == "search_laws":
            done_fields.update(_search_stats_for_log())
        if duration_ms >= _SLOW_TOOL_MS:
            done_fields["slow"] = True
            done_fields["threshold_ms"] = _SLOW_TOOL_MS

        log_fn = LOG.warning if duration_ms >= _SLOW_TOOL_MS else LOG.info
        log_fn(
            "tool_done id=%s name=%s %s",
            call_id,
            tool_name,
            _format_kv(done_fields),
        )

        return result

    return wrapper  # type: ignore[return-value]