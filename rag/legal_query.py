"""Parse Italian legal references in search queries."""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import List, Optional, Tuple


_ARTICLE_RE = re.compile(
    r"\b(?:art(?:icolo)?\.?|artt\.?)\s*"
    r"(\d+(?:\s*[-–]\s*(?:bis|ter|quater|quinquies|sexies|septies|octies|novies|decies|\d+))*)"
    r"(?:\s*[-–]\s*(\d+))?",
    re.IGNORECASE,
)
_LAW_NUM_YEAR_RE = re.compile(
    r"\b(?:legge|l\.?|d\.?lgs\.?|decreto\s+legislativo)\s*"
    r"(\d{1,4})\s*(?:/|del\s+)?\s*(\d{4})\b",
    re.IGNORECASE,
)
_CODICE_REDAZIONALE_RE = re.compile(r"\b(\d{2,3}[A-Z]\d{3,6})\b")
_URN_RE = re.compile(r"\burn:nir:[^\s]+\b", re.IGNORECASE)

_KNOWN_ACTS: List[Tuple[Tuple[str, ...], str, str]] = [
    (("codice civile", "cod. civile", "c.c.", "cc"), "urn:nir:stato:regio.decreto:1942-03-16;262", "042U0262"),
    (("codice di procedura civile", "c.p.c.", "cpc"), "urn:nir:stato:regio.decreto:1940-10-28;1443", "040U1443"),
    (("legge 220/2012", "l. 220/2012", "legge 11 dicembre 2012"), "urn:nir:stato:legge:2012-12-11;220", "012G0241"),
    (("riforma condominio", "riforma del condominio"), "urn:nir:stato:legge:2012-12-11;220", "012G0241"),
]

_ABROGATED_COLLECTION = "atti_normativi_abrogati_(in_originale)"
_CODICI_COLLECTION = "codici"


@dataclass
class LegalQueryHints:
    """Structured hints extracted from a natural-language legal query."""

    raw_query: str
    urns: List[str] = field(default_factory=list)
    codici_redazionali: List[str] = field(default_factory=list)
    article_nums: List[str] = field(default_factory=list)
    article_ranges: List[Tuple[str, str]] = field(default_factory=list)
    law_refs: List[Tuple[str, str]] = field(default_factory=list)  # (numero, year)
    preferred_collections: List[str] = field(default_factory=list)
    content_terms: List[str] = field(default_factory=list)

    @property
    def has_legal_reference(self) -> bool:
        return bool(
            self.urns
            or self.codici_redazionali
            or self.article_nums
            or self.law_refs
            or self.preferred_collections
        )


def _normalize_article_num(raw: str) -> str:
    return re.sub(r"\s+", "", raw.lower().replace("–", "-"))


def parse_legal_query(query: str, *, query_tokens: Optional[List[str]] = None) -> LegalQueryHints:
    """Extract URN, law-number, article, and collection hints from a query."""
    q = query.strip()
    hints = LegalQueryHints(raw_query=q)

    for match in _URN_RE.finditer(q):
        urn = match.group(0).lower()
        if urn not in hints.urns:
            hints.urns.append(urn)

    for match in _CODICE_REDAZIONALE_RE.finditer(q):
        code = match.group(1).upper()
        if code not in hints.codici_redazionali:
            hints.codici_redazionali.append(code)

    for match in _LAW_NUM_YEAR_RE.finditer(q):
        numero, year = match.group(1), match.group(2)
        ref = (numero, year)
        if ref not in hints.law_refs:
            hints.law_refs.append(ref)
        if numero == "220" and year == "2012":
            _add_known_act(hints, "urn:nir:stato:legge:2012-12-11;220", "012G0241")

    for match in _ARTICLE_RE.finditer(q):
        start = _normalize_article_num(match.group(1))
        end_raw = match.group(2)
        if end_raw:
            end = _normalize_article_num(end_raw)
            pair = (start, end)
            if pair not in hints.article_ranges:
                hints.article_ranges.append(pair)
        elif start not in hints.article_nums:
            hints.article_nums.append(start)

    q_lower = q.lower()
    for aliases, urn, codice in _KNOWN_ACTS:
        if any(alias in q_lower for alias in aliases):
            _add_known_act(hints, urn, codice)

    if any(term in q_lower for term in ("codice civile", "cod. civile", "c.c.", "condominio", "appalto")):
        if _CODICI_COLLECTION not in hints.preferred_collections:
            hints.preferred_collections.append(_CODICI_COLLECTION)

    if query_tokens:
        legal_tokens = {
            "art", "articolo", "artt", "legge", "decreto", "codice", "civile",
            "condominio", "amministratore", "urn", "nir", "comma", "bis", "ter",
        }
        for token in query_tokens:
            if token in legal_tokens:
                continue
            if len(token) >= 3 and token not in hints.content_terms:
                hints.content_terms.append(token)

    return hints


def _add_known_act(hints: LegalQueryHints, urn: str, codice: str) -> None:
    urn = urn.lower()
    if urn not in hints.urns:
        hints.urns.append(urn)
    codice = codice.upper()
    if codice not in hints.codici_redazionali:
        hints.codici_redazionali.append(codice)
    if _CODICI_COLLECTION not in hints.preferred_collections and "codice" in urn:
        pass
    if "legge:2012-12-11;220" in urn:
        if "dl_e_leggi_di_conversione" not in hints.preferred_collections:
            hints.preferred_collections.append("dl_e_leggi_di_conversione")


def abrogated_collection_slug() -> str:
    return _ABROGATED_COLLECTION


def codici_collection_slug() -> str:
    return _CODICI_COLLECTION