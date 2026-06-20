"""Extract amendment targets from amending legislation text."""

from __future__ import annotations

import re
from dataclasses import dataclass
from typing import List, Optional

_CC_URN = "urn:nir:stato:regio.decreto:1942-03-16;262"

_AMENDMENT_RE = re.compile(
    r"(?:all[''']?articolo|l[''']?articolo|agli\s+articoli|articoli?)\s+"
    r"(\d+(?:\s*[-–]\s*(?:bis|ter|quater|quinquies|sexies|septies|octies|novies|decies|\d+))*)"
    r"(?:\s*[-–]\s*(\d+))?"
    r"(?:\s+del\s+codice\s+civile|\s+c\.c\.)?",
    re.IGNORECASE,
)


@dataclass(frozen=True)
class AmendmentRecord:
    amending_urn: str
    amending_titolo: str
    effect_date: Optional[str]
    target_urn: str
    target_article: str
    action: str = "modify"


def _normalize_article(raw: str, secondary: Optional[str] = None) -> str:
    primary = re.sub(r"\s+", "", raw.lower().replace("–", "-"))
    if secondary:
        return f"{primary}-{re.sub(r'\s+', '', secondary.lower())}"
    return primary


def extract_amendments_from_act(
    text: str,
    *,
    amending_urn: str,
    amending_titolo: str = "",
    effect_date: Optional[str] = None,
) -> List[AmendmentRecord]:
    """Find codice civile article amendments referenced in amending act text."""
    records: List[AmendmentRecord] = []
    seen: set[tuple[str, str]] = set()

    for match in _AMENDMENT_RE.finditer(text or ""):
        article = _normalize_article(match.group(1), match.group(2))
        key = (_CC_URN, article)
        if key in seen:
            continue
        seen.add(key)
        snippet = match.group(0).lower()
        action = "replace" if "sostituito" in snippet else "modify"
        records.append(
            AmendmentRecord(
                amending_urn=amending_urn,
                amending_titolo=amending_titolo,
                effect_date=effect_date,
                target_urn=_CC_URN,
                target_article=article,
                action=action,
            )
        )

    return records