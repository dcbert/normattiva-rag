"""Tool definitions and implementations for the Normattiva MCP Server.

These tools will eventually call into the real RAG retriever.
For now they contain working stubs + clear TODOs.
"""
from typing import List, Dict, Any, Optional
from mcp.server.fastmcp import FastMCP

# This will be replaced with real retriever later
# from rag.retriever import search_laws as real_search_laws


def get_tools_server() -> FastMCP:
    """Create and configure the MCP server with all tools."""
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
        Search Italian legislation using natural language.

        Args:
            query: Natural language query (e.g. "diritto al risarcimento danni", "lavoro agile 2025")
            limit: Max number of results to return
            vigente_only: Only return currently in-force laws
            collection: Filter by collection (e.g. "Codici", "Decreti Legislativi")
            after_date: Only laws published after this date (YYYY-MM-DD)

        Returns:
            List of matching laws with metadata and relevance score
        """
        # TODO: Replace with real hybrid retriever call
        # return real_search_laws(query, limit=limit, vigente_only=vigente_only, ...)

        return [
            {
                "urn": "urn:nir:stato:legge:2023-12-15;123",
                "titolo": "Disposizioni in materia di lavoro agile e smart working",
                "tipo": "LEGGE",
                "data": "2023-12-15",
                "vigente": True,
                "score": 0.92,
                "snippet": "Il datore di lavoro deve garantire...",
                "collection": "Leggi ordinarie",
            },
            {
                "urn": "urn:nir:stato:decreto.legislativo:2022-06-30;104",
                "titolo": "Attuazione della direttiva (UE) 2019/1152 relativa a condizioni di lavoro trasparenti",
                "tipo": "DECRETO LEGISLATIVO",
                "data": "2022-06-30",
                "vigente": True,
                "score": 0.87,
                "snippet": "Il lavoratore ha diritto...",
                "collection": "Decreti Legislativi",
            },
        ][:limit]

    @mcp.tool()
    def get_law_by_urn(urn: str) -> Dict[str, Any]:
        """
        Retrieve full metadata and consolidated text for a specific law by its URN.

        Args:
            urn: The canonical URN of the act (e.g. urn:nir:stato:legge:2023-12-15;123)

        Returns:
            Full act metadata + consolidated text (or summary if very long)
        """
        # TODO: Connect to real retriever / database
        return {
            "urn": urn,
            "titolo": "Disposizioni in materia di lavoro agile e smart working",
            "tipo": "LEGGE",
            "data_emanazione": "2023-12-15",
            "vigente": True,
            "testo_consolidato": "[Full consolidated text would be returned here...]\n\nArt. 1 ...\nArt. 2 ...",
            "ultima_modifica": "2025-03-10",
            "gazzetta_ufficiale": "GU Serie Generale n. 298 del 22-12-2023",
        }

    @mcp.tool()
    def get_article(urn: str, article_num: str) -> Dict[str, Any]:
        """
        Get a specific article from a law with surrounding context.

        Args:
            urn: URN of the parent act
            article_num: Article number (e.g. "5", "2043-bis")

        Returns:
            Article text + metadata + amendment history
        """
        return {
            "urn": urn,
            "article_num": article_num,
            "heading": "Responsabilità civile",
            "text": "Chiunque cagiona danno ad altri...",
            "vigente": True,
            "amended_by": ["urn:nir:stato:legge:2024-..."],
            "context_before": "Art. 4 ...",
            "context_after": "Art. 6 ...",
        }

    @mcp.tool()
    def find_amendments(urn: str, article_num: Optional[str] = None) -> List[Dict[str, Any]]:
        """
        Find all laws and articles that amended a given act (or specific article).

        Args:
            urn: URN of the target act
            article_num: Optional - if provided, only amendments to this article

        Returns:
            List of amending acts with details
        """
        return [
            {
                "amending_urn": "urn:nir:stato:legge:2025-02-10;18",
                "amending_title": "Legge di conversione del DL 1/2025",
                "date": "2025-02-10",
                "type": "modifica",
                "target_article": article_num or "multiple",
            }
        ]

    @mcp.tool()
    def list_collections() -> List[str]:
        """List all available collections in the Normattiva corpus."""
        return [
            "Codici",
            "Leggi costituzionali",
            "Decreti Legislativi",
            "DL e leggi di conversione",
            "Testi Unici",
            "Atti di recepimento direttive UE",
            "Leggi ordinarie",
            # ... more
        ]

    @mcp.tool()
    def get_status() -> Dict[str, Any]:
        """Get current status of the Normattiva RAG system (data freshness, index size, etc.)."""
        return {
            "status": "operational",
            "last_sync": "2026-06-17T14:30:00Z",
            "total_acts": 284731,
            "total_articles_indexed": 1240000,
            "data_source": "dati.normattiva.it (CC-BY 4.0)",
            "note": "This is currently running with mock data. Real retriever coming soon.",
        }

    return mcp
