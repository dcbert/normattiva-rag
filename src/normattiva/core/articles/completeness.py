"""Heuristics for detecting incomplete article extraction."""

from __future__ import annotations

import re
from typing import Dict, List

from .parser import ArticleChunk, parse_articles_with_offsets

_SUSPICIOUS_TAIL_RE = re.compile(
    r"(?:\.\.\.|truncat|incomplet|da completare)$",
    re.IGNORECASE,
)


def assess_article_completeness(body: str) -> Dict[str, object]:
    """Return simple completeness metrics for parsed article coverage."""
    articles: List[ArticleChunk] = parse_articles_with_offsets(body)
    suspicious = [
        art.article_num
        for art in articles
        if _SUSPICIOUS_TAIL_RE.search((art.text or "").strip()[-40:])
    ]
    return {
        "article_count": len(articles),
        "has_articles": bool(articles),
        "suspicious_articles": suspicious,
        "complete": bool(articles) and not suspicious,
    }