"""Post-parse validation for ingestion completeness."""

from __future__ import annotations

from typing import Dict, Optional

_CONSOLIDATED_CODICI = frozenset({
    "042U0262",
    "040U1443",
    "042U0318",
    "030U1398",
    "042U0327",
})

_APPROVAL_TITLE_PHRASES = (
    "approvazione del testo del codice",
    "approvazione del codice",
    "testo unico del",
    "testo coordinato",
    "disposizioni per l'attuazione del codice civile",
)


def _looks_like_consolidated_code(titolo: str, codice: str) -> bool:
    if codice in _CONSOLIDATED_CODICI:
        return True

    titolo_lower = titolo.lower()
    if any(phrase in titolo_lower for phrase in _APPROVAL_TITLE_PHRASES):
        return True

    return "codice" in titolo_lower and "approvazione" in titolo_lower


def _article_text_len(parsed: Dict) -> int:
    total = 0
    for art in parsed.get("articles") or []:
        total += len(art.get("text") or "")
    total += len(parsed.get("body_text") or "")
    return total


def is_incomplete_consolidated_code(
    parsed: Dict,
    *,
    raw_xml_size: Optional[int] = None,
) -> bool:
    """Return True when a large consolidated code was parsed with almost no body."""
    if parsed.get("error"):
        return False

    titolo = parsed.get("titolo") or ""
    codice = (parsed.get("codice_redazionale") or "").upper()
    article_count = len(parsed.get("articles") or [])
    text_len = _article_text_len(parsed)

    if not _looks_like_consolidated_code(titolo, codice):
        return False

    if article_count >= 100 and text_len >= 50_000:
        return False

    if raw_xml_size and raw_xml_size > 100_000 and text_len < 10_000:
        return True

    if article_count <= 5 and text_len < 5_000:
        return True

    return False


def validation_warning(parsed: Dict, *, raw_xml_size: Optional[int] = None) -> Optional[str]:
    if is_incomplete_consolidated_code(parsed, raw_xml_size=raw_xml_size):
        titolo = parsed.get("titolo") or parsed.get("urn") or "unknown act"
        return (
            f"Incomplete consolidated code parse for {titolo!r}: "
            f"{len(parsed.get('articles') or [])} articles, "
            f"{_article_text_len(parsed)} chars of text"
        )
    return None