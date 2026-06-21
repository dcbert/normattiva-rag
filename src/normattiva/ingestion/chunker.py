"""Chunking logic for legal documents."""

from __future__ import annotations

import re
from typing import Dict, List, Optional, Tuple


ARTICLE_HEADING_RE = re.compile(
    r"^(Art(?:icolo)?\.?\s*\d+(?:\s*[-–]\s*(?:bis|ter|quater|quinquies|sexies|septies|octies|novies|decies|\d+))*)"
    r"(?:\s*[-–]\s*(\d+))?\s*\.?",
    re.IGNORECASE | re.MULTILINE,
)

ARTICLE_HEADING_TOKEN_RE = re.compile(
    r"\*{0,2}Art(?:icolo)?\.?\s*\d+(?:\s*[-–]\s*(?:bis|ter|quater|quinquies|sexies|septies|octies|novies|decies|\d+))*"
    r"(?:\s*[-–]\s*\d+)?\s*\.?\s*\*{0,2}$",
)

# Only split on line-start headings (capital "Art…"). Inline cross-references such as
# "dell'articolo 4" must not start a new article chunk.
ARTICLE_SPLIT_RE = re.compile(
    r"(?:^|\n)\s*"
    r"(\*{0,2}Art(?:icolo)?\.?\s*\d+(?:\s*[-–]\s*(?:bis|ter|quater|quinquies|sexies|septies|octies|novies|decies|\d+))*)"
    r"(?:\s*[-–]\s*\d+)?\s*\.?"
    r"\s*\*{0,2}",
    re.MULTILINE,
)


def normalize_article_num(raw: str) -> str:
    return re.sub(r"\s+", "", (raw or "").lower().replace("–", "-"))


def parse_articles_from_text(text: str) -> List[Dict[str, str]]:
    """Split plain legal text into article dicts (`num`, `heading`, `text`)."""
    text = (text or "").strip()
    if not text:
        return []

    parts = ARTICLE_SPLIT_RE.split(text)
    articles: List[Dict[str, str]] = []
    idx = 0
    while idx < len(parts):
        part = parts[idx].strip()
        if part and ARTICLE_HEADING_TOKEN_RE.fullmatch(part):
            num = part.rstrip(".")
            body = (parts[idx + 1] or "").strip() if idx + 1 < len(parts) else ""
            if num or body:
                articles.append({"num": num, "heading": "", "text": body})
            idx += 2
            continue
        idx += 1

    if articles:
        return articles

    match = ARTICLE_HEADING_RE.match(text)
    if match:
        return [{"num": match.group(0).strip().rstrip("."), "heading": "", "text": text[match.end():].strip()}]

    return []


def extract_article_from_body(body: str, article_num: str) -> Optional[Tuple[str, str]]:
    """Return (normalized_num, article_text) for a markdown/plain body."""
    target = normalize_article_num(article_num)
    chunks = parse_articles_from_text(body)
    for art in chunks:
        num = normalize_article_num(art.get("num", ""))
        if num == target or num.endswith(target) or target in num:
            return art.get("num", ""), art.get("text", "")
    return None


def chunk_by_article(parsed_act: Dict) -> List[Dict]:
    """
    Naive but useful first version: split body_text into articles when possible.
    Returns list of chunk dicts with rich metadata for search indexing.
    """
    body = parsed_act.get("body_text", "")
    metadata = {
        k: v for k, v in parsed_act.items() 
        if k not in ["body_text"]
    }

    chunks = []

    parts = ARTICLE_SPLIT_RE.split(body)
    current_article = " preamble or general provisions"
    current_text = ""

    for i, part in enumerate(parts):
        if part and ARTICLE_HEADING_TOKEN_RE.fullmatch(part.strip()):
            if current_text.strip():
                chunks.append({
                    "chunk_type": "article",
                    "article_ref": current_article.strip(),
                    "text": current_text.strip(),
                    **metadata
                })
            current_article = part
            current_text = ""
        else:
            current_text += (part or "") + "\n"

    # Add last chunk
    if current_text.strip():
        chunks.append({
            "chunk_type": "article",
            "article_ref": current_article.strip(),
            "text": current_text.strip(),
            **metadata
        })

    # Fallback: if no articles found, make one big chunk
    if not chunks:
        chunks.append({
            "chunk_type": "full_act",
            "article_ref": "full",
            "text": body,
            **metadata
        })

    return chunks


def chunk_by_section(parsed_act: Dict) -> List[Dict]:
    """Placeholder for future hierarchical section-based chunking."""
    return chunk_by_article(parsed_act)  # For now, same as article
