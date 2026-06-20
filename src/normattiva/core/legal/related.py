"""Discover related norms via curated legal institutes."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any, Dict, List, Optional

from normattiva.config import RESOURCES_DIR

_INSTITUTES_FILE = RESOURCES_DIR / "legal_institutes.json"


def _load_institutes() -> Dict[str, Any]:
    if not _INSTITUTES_FILE.exists():
        return {}
    return json.loads(_INSTITUTES_FILE.read_text(encoding="utf-8"))


def _find_institute_for_article(urn: str, article_num: str) -> Optional[str]:
    data = _load_institutes()
    target_urn = urn.lower()
    target_article = article_num.strip().lower()
    for slug, institute in (data.get("institutes") or {}).items():
        for anchor in institute.get("anchor_acts", []):
            if (anchor.get("urn") or "").lower() != target_urn:
                continue
            articles = [str(a).lower() for a in anchor.get("articles", [])]
            if target_article in articles:
                return slug
    return None


def get_related_norms(
    *,
    legal_institute: Optional[str] = None,
    urn: Optional[str] = None,
    article_num: Optional[str] = None,
    max_related: int = 10,
) -> Dict[str, Any]:
    """Return related legislation for a legal institute or anchor article."""
    data = _load_institutes()
    institutes = data.get("institutes") or {}

    institute_slug = legal_institute
    if not institute_slug and urn and article_num:
        institute_slug = _find_institute_for_article(urn, article_num)

    if not institute_slug or institute_slug not in institutes:
        return {
            "anchor": {"institute": institute_slug},
            "related": [],
        }

    institute = institutes[institute_slug]
    related = list(institute.get("related", []))[:max_related]
    return {
        "anchor": {
            "institute": institute_slug,
            "label": institute.get("label"),
            "anchor_acts": institute.get("anchor_acts", []),
        },
        "related": related,
    }