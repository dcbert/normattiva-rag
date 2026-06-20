"""Higher-level law retrieval combining catalog lookup and article parsing."""

from __future__ import annotations

from typing import Any, Dict, List, Optional

from normattiva.core.articles.parser import parse_commas
from normattiva.core.retrieval.filesystem import (
    get_act_metadata,
    get_article_by_urn,
    get_file_by_urn,
    list_act_articles,
)


def retrieve_law(urn: str, *, include_body: bool = True) -> Dict[str, Any]:
    """Retrieve a law by URN with normalized response fields."""
    if not include_body:
        meta = get_act_metadata(urn)
        if not meta:
            return {"error": "Law not found", "urn": urn}
        return meta

    doc = get_file_by_urn(urn)
    if not doc:
        return {"error": "Law not found", "urn": urn}

    return {
        "urn": doc.get("urn") or urn,
        "titolo": doc.get("titolo"),
        "tipo": doc.get("tipo"),
        "numero": doc.get("numero"),
        "collection": doc.get("collection"),
        "data": doc.get("data_emanazione") or doc.get("data"),
        "vigente": doc.get("vigente", True),
        "testo": doc.get("body", ""),
        "file_path": doc.get("file_path"),
        "codice_redazionale": doc.get("codice_redazionale"),
    }


def retrieve_law_article(
    urn: str,
    article_num: str,
    *,
    include_commas: bool = False,
) -> Dict[str, Any]:
    """Retrieve one article with optional comma breakdown."""
    found = get_article_by_urn(urn, article_num)
    if not found:
        doc = get_file_by_urn(urn)
        if not doc:
            return {"error": "Law not found", "urn": urn}
        return {
            "urn": urn,
            "article_num": article_num,
            "error": "Article not found in document",
            "source_file": doc.get("file_path"),
        }

    result: Dict[str, Any] = {
        "urn": urn,
        "article_num": found.get("article_num") or article_num,
        "text": found.get("text", ""),
        "heading": found.get("heading"),
        "source_file": (get_file_by_urn(urn) or {}).get("file_path"),
    }
    if include_commas:
        result["commas"] = parse_commas(found.get("text", ""))
    return result


def get_consolidated_article(urn: str, article_num: str) -> Dict[str, Any]:
    """Return consolidated article text for codes (Codice Civile, etc.)."""
    meta = get_act_metadata(urn)
    if not meta:
        return {"error": "Act not found", "urn": urn}

    article = retrieve_law_article(urn, article_num, include_commas=True)
    if article.get("error"):
        return article

    articles: List[Dict[str, Any]] = list_act_articles(urn)
    return {
        "urn": urn,
        "titolo": meta.get("titolo"),
        "collection": meta.get("collection"),
        "article_num": article.get("article_num"),
        "text": article.get("text", ""),
        "heading": article.get("heading"),
        "commas": article.get("commas", []),
        "total_articles": len(articles),
        "consolidated": True,
    }