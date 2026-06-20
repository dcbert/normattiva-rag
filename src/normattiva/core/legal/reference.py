"""Resolve natural-language Italian legal references to canonical URNs."""

from __future__ import annotations

from typing import Any, Dict, Optional

from normattiva.core.search.legal_query import parse_legal_query

_KNOWN_RESOLUTIONS = {
    "urn:nir:stato:regio.decreto:1942-03-16;262": {
        "titolo": "Codice civile",
        "tipo": "REGIO DECRETO",
        "codice_redazionale": "042U0262",
    },
    "urn:nir:stato:legge:2012-12-11;220": {
        "titolo": "Legge 11 dicembre 2012, n. 220",
        "tipo": "LEGGE",
        "codice_redazionale": "012G0241",
    },
}


def resolve_legal_reference(query: str) -> Dict[str, Any]:
    """Resolve a free-text legal reference to URN + optional article number."""
    hints = parse_legal_query(query)
    resolved: Optional[Dict[str, Any]] = None
    confidence = 0.0

    if hints.urns:
        urn = hints.urns[0]
        meta = _KNOWN_RESOLUTIONS.get(urn, {})
        resolved = {
            "urn": urn,
            "titolo": meta.get("titolo"),
            "tipo": meta.get("tipo"),
            "codice_redazionale": meta.get("codice_redazionale") or (
                hints.codici_redazionali[0] if hints.codici_redazionali else None
            ),
        }
        if hints.article_nums:
            resolved["article_num"] = hints.article_nums[0]
        confidence = 0.95 if hints.article_nums else 0.9

    elif hints.law_refs:
        numero, year = hints.law_refs[0]
        for urn, meta in _KNOWN_RESOLUTIONS.items():
            if f";{numero}" in urn and year in urn:
                resolved = {"urn": urn, **meta}
                confidence = 0.9
                break

    if resolved and hints.article_nums and "article_num" not in resolved:
        resolved["article_num"] = hints.article_nums[0]
        confidence = max(confidence, 0.85)

    return {
        "query": query,
        "resolved": resolved,
        "confidence": round(confidence, 2),
        "hints": {
            "urns": hints.urns,
            "article_nums": hints.article_nums,
            "law_refs": hints.law_refs,
            "codici_redazionali": hints.codici_redazionali,
        },
    }