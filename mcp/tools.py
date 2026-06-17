"""Tool definitions for Normattiva MCP Server.

Now using real filesystem search over saved Markdown files.
"""
from typing import List, Dict, Any, Optional
from mcp.server.fastmcp import FastMCP

from rag.filesystem_search import search_filesystem, get_file_by_urn


def get_tools_server() -> FastMCP:
    mcp = FastMCP("Normattiva RAG - Italian Law")

    @mcp.tool()
    def search_laws(
        query: str,
        limit: int = 10,
        vigente_only: bool = True,
        collection: Optional[str] = None,
        after_date: Optional[str] = None,
    ) -> List[Dict[str, Any]]:
        """
        Search Italian legislation using natural language over the local Markdown corpus.

        The search runs directly on files saved in data/processed/.
        """
        return search_filesystem(
            query=query,
            limit=limit,
            vigente_only=vigente_only,
            collection=collection,
            after_date=after_date,
        )

    @mcp.tool()
    def get_law_by_urn(urn: str) -> Dict[str, Any]:
        """
        Retrieve full content of a law by its canonical URN.
        """
        doc = get_file_by_urn(urn)
        if not doc:
            return {"error": "Law not found", "urn": urn}

        return {
            "urn": doc.get("urn"),
            "titolo": doc.get("titolo"),
            "tipo": doc.get("tipo"),
            "data": doc.get("data_emanazione") or doc.get("data"),
            "vigente": doc.get("vigente", True),
            "testo": doc.get("body", ""),
            "file_path": doc.get("file_path"),
        }

    @mcp.tool()
    def get_article(urn: str, article_num: str) -> Dict[str, Any]:
        """
        Get a specific article. (Basic version - can be improved later)
        """
        doc = get_file_by_urn(urn)
        if not doc:
            return {"error": "Law not found"}

        body = doc.get("body", "")
        # Simple article extraction
        import re
        pattern = rf'(Art(?:icolo)?\.?\s*{re.escape(article_num)}[\s\-–]*)'
        match = re.search(pattern, body, re.IGNORECASE)

        if match:
            start = match.start()
            # Get ~800 chars after the article number
            snippet = body[start : start + 800]
            return {
                "urn": urn,
                "article_num": article_num,
                "text": snippet,
                "source_file": doc.get("file_path"),
            }
        else:
            return {
                "urn": urn,
                "article_num": article_num,
                "error": "Article not found in document",
            }

    @mcp.tool()
    def find_amendments(urn: str, article_num: Optional[str] = None) -> List[Dict[str, Any]]:
        """
        Placeholder - will be improved when we have amendment graph.
        """
        return [{
            "message": "Amendment tracking not yet implemented in filesystem mode.",
            "urn": urn
        }]

    @mcp.tool()
    def list_collections() -> List[str]:
        """List collections that have been ingested."""
        if not PROCESSED_DIR.exists():
            return []
        return [d.name for d in PROCESSED_DIR.iterdir() if d.is_dir()]

    @mcp.tool()
    def get_status() -> Dict[str, Any]:
        """System status based on filesystem."""
        total_files = 0
        if PROCESSED_DIR.exists():
            for _ in PROCESSED_DIR.rglob("*.md"):
                total_files += 1

        return {
            "status": "filesystem_mode",
            "processed_directory": str(PROCESSED_DIR),
            "total_markdown_files": total_files,
            "note": "Searching directly over saved .md files. Vector search can be added later.",
        }

    return mcp


from pathlib import Path as _Path
PROCESSED_DIR = _Path(os.getenv("PROCESSED_DIR", "./data/processed"))
