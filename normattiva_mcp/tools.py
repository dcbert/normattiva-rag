"""Tool definitions for Normattiva MCP Server."""

import os
from pathlib import Path as _Path
from typing import Any, Dict, List, Optional

from mcp.server.auth.settings import AuthSettings
from mcp.server.fastmcp import FastMCP
from pydantic import AnyHttpUrl

from normattiva_mcp.auth import StaticTokenVerifier
from normattiva_mcp.observability import log_http_request, log_tool_call
from rag.filesystem_search import (
    get_article_by_urn,
    get_file_by_urn,
    list_ingested_collections,
    load_collection_index,
    load_manifest,
    search_filesystem,
)


PROCESSED_DIR = _Path(os.getenv("PROCESSED_DIR", "./data/processed"))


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
    ) -> List[Dict[str, Any]]:
        """Search Italian legislation over the local Markdown corpus."""
        return search_filesystem(
            query=query,
            limit=limit,
            vigente_only=vigente_only,
            collection=collection,
            after_date=after_date,
        )

    @mcp.tool()
    @log_tool_call
    def get_law_by_urn(urn: str) -> Dict[str, Any]:
        """Retrieve full content of a law by its canonical URN."""
        doc = get_file_by_urn(urn)
        if not doc:
            return {"error": "Law not found", "urn": urn}

        return {
            "urn": doc.get("urn"),
            "titolo": doc.get("titolo"),
            "tipo": doc.get("tipo"),
            "numero": doc.get("numero"),
            "collection": doc.get("collection"),
            "data": doc.get("data_emanazione") or doc.get("data"),
            "vigente": doc.get("vigente", True),
            "testo": doc.get("body", ""),
            "file_path": doc.get("file_path"),
        }

    @mcp.tool()
    @log_tool_call
    def get_article(urn: str, article_num: str) -> Dict[str, Any]:
        """Get a specific article from a law by URN."""
        found = get_article_by_urn(urn, article_num)
        if found:
            doc = get_file_by_urn(urn)
            return {
                "urn": urn,
                "article_num": found.get("article_num") or article_num,
                "text": found.get("text", ""),
                "source_file": doc.get("file_path") if doc else None,
            }

        doc = get_file_by_urn(urn)
        if not doc:
            return {"error": "Law not found", "urn": urn}

        return {
            "urn": urn,
            "article_num": article_num,
            "error": "Article not found in document",
            "source_file": doc.get("file_path"),
        }

    @mcp.tool()
    @log_tool_call
    def list_collections() -> List[Dict[str, Any]]:
        """List ingested collections with act counts and paths."""
        return list_ingested_collections()

    @mcp.tool()
    @log_tool_call
    def list_laws_in_collection(
        collection: str,
        limit: int = 50,
        query: Optional[str] = None,
        include_body: bool = False,
    ) -> List[Dict[str, Any]]:
        """List acts in a collection using its index.json (fast lookup)."""
        index = load_collection_index(collection)
        if not index:
            return [{"error": f"Collection not found or not indexed: {collection}"}]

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
        return trimmed

    @mcp.tool()
    @log_tool_call
    def find_amendments(urn: str, article_num: Optional[str] = None) -> List[Dict[str, Any]]:
        """Placeholder for amendment graph support."""
        return [{
            "message": "Amendment tracking not yet implemented in filesystem mode.",
            "urn": urn,
        }]

    @mcp.tool()
    @log_tool_call
    def get_status() -> Dict[str, Any]:
        """System status based on filesystem layout and manifest."""
        manifest = load_manifest()
        collections = list_ingested_collections()
        total_files = sum(c.get("act_count", 0) for c in collections)

        search_index = manifest.get("search_index") or {}
        return {
            "status": "filesystem_mode",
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
            "Run `python -m ingestion.build_search_index` once for fast body search.",
        }

    return mcp