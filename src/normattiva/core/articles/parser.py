"""Article parser v2 with character-offset tracking."""

from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Dict, List, Optional, Tuple

from normattiva.ingestion.chunker import ARTICLE_SPLIT_RE


_ARTICLE_MARKER_RE = re.compile(
    r"\*{0,2}Art(?:icolo)?\.?\s*"
    r"(\d+(?:\s*[-–]\s*(?:bis|ter|quater|quinquies|sexies|septies|octies|novies|decies|\d+))*)"
    r"(?:\s*[-–]\s*(\d+))?\s*\.?",
    re.IGNORECASE,
)

_COMMA_RE = re.compile(
    r"^(\d+(?:\s*[-–]\s*(?:bis|ter|quater|quinquies|sexies|septies|octies|novies|decies|\d+))?)\.\s+",
    re.MULTILINE,
)


@dataclass(frozen=True)
class ArticleChunk:
    article_num: str
    heading: str
    text: str
    start_offset: int
    end_offset: int

    @property
    def char_count(self) -> int:
        return self.end_offset - self.start_offset


def normalize_article_num(raw: str) -> str:
    return re.sub(r"\s+", "", (raw or "").lower().replace("–", "-"))


def _extract_article_number(marker: str) -> str:
    match = _ARTICLE_MARKER_RE.search(marker)
    if not match:
        return normalize_article_num(marker)
    primary = match.group(1) or ""
    secondary = match.group(2)
    if secondary:
        return normalize_article_num(f"{primary}-{secondary}")
    return normalize_article_num(primary)


def parse_articles_with_offsets(text: str) -> List[ArticleChunk]:
    """Split legal markdown/plain text into articles with byte offsets."""
    text = text or ""
    if not text.strip():
        return []

    parts = ARTICLE_SPLIT_RE.split(text)
    articles: List[ArticleChunk] = []
    cursor = 0
    idx = 0

    while idx < len(parts):
        part = parts[idx]
        if part and ARTICLE_SPLIT_RE.fullmatch(part.strip()):
            marker = part.strip()
            body = parts[idx + 1] if idx + 1 < len(parts) else ""
            marker_start = text.find(marker, cursor)
            if marker_start < 0:
                marker_start = cursor
            body_start = marker_start + len(marker)
            body_end = body_start + len(body)
            heading = ""
            body_text = body.strip()
            if "—" in body_text[:120]:
                first_line, _, rest = body_text.partition("\n")
                if "—" in first_line:
                    heading = first_line.strip()
                    body_text = rest.strip()

            articles.append(
                ArticleChunk(
                    article_num=_extract_article_number(marker),
                    heading=heading,
                    text=body_text,
                    start_offset=marker_start,
                    end_offset=body_end,
                )
            )
            cursor = body_end
            idx += 2
            continue
        idx += 1

    if articles:
        return articles

    match = _ARTICLE_MARKER_RE.search(text)
    if match:
        start = match.start()
        return [
            ArticleChunk(
                article_num=_extract_article_number(match.group(0)),
                heading="",
                text=text[match.end() :].strip(),
                start_offset=start,
                end_offset=len(text),
            )
        ]

    return []


def extract_article_from_body_v2(
    body: str,
    article_num: str,
) -> Optional[Tuple[ArticleChunk, List[ArticleChunk]]]:
    """Return exact article match and full article list (no fuzzy prefix matching)."""
    target = normalize_article_num(article_num)
    articles = parse_articles_with_offsets(body)
    for art in articles:
        if art.article_num == target:
            return art, articles
    return None


def parse_commas(text: str) -> List[Dict[str, str]]:
    """Split numbered comma clauses (1., 2., …) from article body text."""
    text = (text or "").strip()
    if not text:
        return []

    matches = list(_COMMA_RE.finditer(text))
    if not matches:
        return []

    commas: List[Dict[str, str]] = []
    for i, match in enumerate(matches):
        comma_id = normalize_article_num(match.group(1))
        start = match.end()
        end = matches[i + 1].start() if i + 1 < len(matches) else len(text)
        commas.append({
            "id": comma_id,
            "text": text[start:end].strip(),
        })
    return commas