"""Tool definitions for Normattiva MCP Server (v2 — 14 tools)."""

from __future__ import annotations

from typing import Any, Dict, List, Optional

from mcp.server.auth.settings import AuthSettings
from mcp.server.fastmcp import FastMCP
from pydantic import AnyHttpUrl

from normattiva.config import PROCESSED_DIR
from normattiva.core.legal.amendments import extract_amendments_from_act
from normattiva.core.legal.reference import resolve_legal_reference as resolve_reference
from normattiva.core.legal.related import get_related_norms as discover_related_norms
from normattiva.core.retrieval.filesystem import (
    get_act_metadata as fetch_act_metadata,
    get_file_by_urn,
    list_act_articles,
    list_ingested_collections,
    load_collection_index,
    load_manifest,
    search_articles as search_articles_index,
    search_filesystem,
)
from normattiva.core.retrieval.law import (
    get_consolidated_article as fetch_consolidated_article,
    retrieve_law,
    retrieve_law_article,
)
from normattiva.core.schema import ToolTimer, wrap_response
from normattiva.mcp.auth import StaticTokenVerifier
from normattiva.mcp.observability import log_http_request, log_tool_call


def get_tools_server(
    *,
    host: str = "127.0.0.1",
    port: int = 8000,
    api_token: Optional[str] = None,
    public_url: Optional[str] = None,
) -> FastMCP:
    auth: AuthSettings | None = None
    token_verifier: StaticTokenVerifier | None = None
    if api_token:
        base_url = (public_url or f"http://{host}:{port}").rstrip("/")
        auth = AuthSettings(
            issuer_url=AnyHttpUrl(f"{base_url}/"),
            resource_server_url=AnyHttpUrl(f"{base_url}/mcp"),
        )
        token_verifier = StaticTokenVerifier(api_token)

    mcp = FastMCP(
        "Normattiva RAG - Italian Law",
        host=host,
        port=port,
        auth=auth,
        token_verifier=token_verifier,
    )

    @mcp.custom_route("/health", methods=["GET"])
    async def health_check(request):
        import time

        from starlette.responses import JSONResponse

        t0 = time.perf_counter()
        response = JSONResponse({"status": "ok", "service": "normattiva-mcp"})
        client = request.client.host if request.client else None
        log_http_request(
            method=request.method,
            path=request.url.path,
            status=response.status_code,
            duration_ms=(time.perf_counter() - t0) * 1000,
            client=client,
        )
        return response

    @mcp.tool()
    @log_tool_call
    def search_laws(
        query: str,
        limit: int = 10,
        vigente_only: bool = True,
        collection: Optional[str] = None,
        after_date: Optional[str] = None,
    ) -> Dict[str, Any]:
        """Search Italian legislation over the local Markdown corpus."""
        with ToolTimer() as timer:
            results = search_filesystem(
                query=query,
                limit=limit,
                vigente_only=vigente_only,
                collection=collection,
                after_date=after_date,
            )
        return wrap_response("search_laws", results, duration_ms=timer.duration_ms)

    @mcp.tool()
    @log_tool_call
    def search_articles(
        query: str,
        limit: int = 10,
        vigente_only: bool = True,
        collection: Optional[str] = None,
    ) -> Dict[str, Any]:
        """Search article-level FTS index across the corpus."""
        with ToolTimer() as timer:
            results = search_articles_index(
                query=query,
                limit=limit,
                vigente_only=vigente_only,
                collection=collection,
            )
        return wrap_response("search_articles", results, duration_ms=timer.duration_ms)

    @mcp.tool()
    @log_tool_call
    def list_articles(urn: str) -> Dict[str, Any]:
        """List all articles indexed or parsed for an act."""
        with ToolTimer() as timer:
            articles = list_act_articles(urn)
        return wrap_response("list_articles", articles, duration_ms=timer.duration_ms)

    @mcp.tool()
    @log_tool_call
    def get_articles(urn: str, article_nums: List[str]) -> Dict[str, Any]:
        """Retrieve multiple articles from one act by number."""
        with ToolTimer() as timer:
            articles = [
                retrieve_law_article(urn, num)
                for num in article_nums
            ]
        return wrap_response("get_articles", articles, duration_ms=timer.duration_ms)

    @mcp.tool()
    @log_tool_call
    def get_consolidated_article(urn: str, article_num: str) -> Dict[str, Any]:
        """Get consolidated code article text with comma breakdown."""
        with ToolTimer() as timer:
            result = fetch_consolidated_article(urn, article_num)
        if result.get("error"):
            return wrap_response(
                "get_consolidated_article",
                None,
                duration_ms=timer.duration_ms,
                error=result["error"],
            )
        return wrap_response("get_consolidated_article", result, duration_ms=timer.duration_ms)

    @mcp.tool()
    @log_tool_call
    def get_law_by_urn(urn: str) -> Dict[str, Any]:
        """Retrieve full content of a law by its canonical URN."""
        with ToolTimer() as timer:
            result = retrieve_law(urn)
        if result.get("error"):
            return wrap_response("get_law_by_urn", None, duration_ms=timer.duration_ms, error=result["error"])
        return wrap_response("get_law_by_urn", result, duration_ms=timer.duration_ms)

    @mcp.tool()
    @log_tool_call
    def get_article(urn: str, article_num: str) -> Dict[str, Any]:
        """Get a specific article from a law by URN."""
        with ToolTimer() as timer:
            result = retrieve_law_article(urn, article_num)
        if result.get("error"):
            return wrap_response("get_article", None, duration_ms=timer.duration_ms, error=result["error"])
        return wrap_response("get_article", result, duration_ms=timer.duration_ms)

    @mcp.tool()
    @log_tool_call
    def get_act_metadata(urn: str) -> Dict[str, Any]:
        """Return act metadata without loading full body text."""
        with ToolTimer() as timer:
            meta = fetch_act_metadata(urn)
        if not meta:
            return wrap_response("get_act_metadata", None, duration_ms=timer.duration_ms, error="Act not found")
        return wrap_response("get_act_metadata", meta, duration_ms=timer.duration_ms)

    @mcp.tool()
    @log_tool_call
    def resolve_legal_reference(query: str) -> Dict[str, Any]:
        """Resolve a natural-language legal reference to URN and article."""
        with ToolTimer() as timer:
            result = resolve_reference(query)
        return wrap_response("resolve_legal_reference", result, duration_ms=timer.duration_ms)

    @mcp.tool()
    @log_tool_call
    def get_related_norms(
        legal_institute: Optional[str] = None,
        urn: Optional[str] = None,
        article_num: Optional[str] = None,
        max_related: int = 10,
    ) -> Dict[str, Any]:
        """Discover related legislation for a legal institute or anchor article."""
        with ToolTimer() as timer:
            result = discover_related_norms(
                legal_institute=legal_institute,
                urn=urn,
                article_num=article_num,
                max_related=max_related,
            )
        return wrap_response("get_related_norms", result, duration_ms=timer.duration_ms)

    @mcp.tool()
    @log_tool_call
    def find_amendments(urn: str, article_num: Optional[str] = None) -> Dict[str, Any]:
        """Find amendments targeting articles in an act (or specific article)."""
        with ToolTimer() as timer:
            doc = get_file_by_urn(urn)
            if not doc:
                return wrap_response(
                    "find_amendments",
                    None,
                    duration_ms=timer.duration_ms,
                    error="Law not found",
                )
            records = extract_amendments_from_act(
                doc.get("body", ""),
                amending_urn=urn,
                amending_titolo=doc.get("titolo") or "",
                effect_date=doc.get("data_emanazione") or doc.get("data"),
            )
            if article_num:
                target = article_num.strip().lower()
                records = [r for r in records if r.target_article == target]
            payload = [
                {
                    "amending_urn": r.amending_urn,
                    "amending_titolo": r.amending_titolo,
                    "effect_date": r.effect_date,
                    "target_urn": r.target_urn,
                    "target_article": r.target_article,
                    "action": r.action,
                }
                for r in records
            ]
        return wrap_response("find_amendments", payload, duration_ms=timer.duration_ms)

    @mcp.tool()
    @log_tool_call
    def list_collections() -> Dict[str, Any]:
        """List ingested collections with act counts and paths."""
        with ToolTimer() as timer:
            collections = list_ingested_collections()
        return wrap_response("list_collections", collections, duration_ms=timer.duration_ms)

    @mcp.tool()
    @log_tool_call
    def list_laws_in_collection(
        collection: str,
        limit: int = 50,
        query: Optional[str] = None,
        include_body: bool = False,
    ) -> Dict[str, Any]:
        """List acts in a collection using its index.json (fast lookup)."""
        with ToolTimer() as timer:
            index = load_collection_index(collection)
            if not index:
                return wrap_response(
                    "list_laws_in_collection",
                    None,
                    duration_ms=timer.duration_ms,
                    error=f"Collection not found or not indexed: {collection}",
                )

            acts = index.get("acts", [])
            if query:
                q = query.lower()
                acts = [
                    act for act in acts
                    if q in (act.get("titolo") or "").lower()
                    or q in (act.get("urn") or "").lower()
                    or q in (act.get("tipo") or "").lower()
                    or q in (act.get("codice_redazionale") or "").lower()
                ]

            trimmed: List[Dict[str, Any]] = []
            for act in acts[:limit]:
                row = dict(act)
                if not include_body:
                    row.pop("body", None)
                trimmed.append(row)
        return wrap_response("list_laws_in_collection", trimmed, duration_ms=timer.duration_ms)

    @mcp.tool()
    @log_tool_call
    def get_status() -> Dict[str, Any]:
        """System status based on filesystem layout and manifest."""
        with ToolTimer() as timer:
            manifest = load_manifest()
            collections = list_ingested_collections()
            total_files = sum(c.get("act_count", 0) for c in collections)
            search_index = manifest.get("search_index") or {}
            payload = {
                "status": "filesystem_mode",
                "version": "2.0.0",
                "processed_directory": str(PROCESSED_DIR),
                "manifest_file": str(PROCESSED_DIR / "manifest.json"),
                "collections_ingested": len(collections),
                "total_markdown_files": total_files,
                "layout": "data/processed/<Collection>/acts/<emettitore>/<tipo>/<year>/<date>_n<numero>.md",
                "manifest_updated_at": manifest.get("updated_at"),
                "search_index_file": str(PROCESSED_DIR / "search.db"),
                "search_index_ready": (PROCESSED_DIR / "search.db").exists(),
                "search_index_updated_at": search_index.get("updated_at"),
                "search_index_acts": search_index.get("acts_indexed"),
                "note": "Use list_collections() and list_laws_in_collection() for navigation. "
                "Run `python -m normattiva.ingestion.build_search_index` once for fast body search.",
            }
        return wrap_response("get_status", payload, duration_ms=timer.duration_ms)

    return mcp