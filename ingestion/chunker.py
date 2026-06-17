"""Chunking logic for legal documents.

v1: Simple article-aware chunking from body text + metadata.
Later versions will do proper hierarchical AKN parsing.
"""
from typing import List, Dict
import re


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

    # Very simple regex-based article splitter (improvable)
    article_pattern = re.compile(
        r'(Art(?:icolo)?\.?\s*\d+[\-\.\s]*[a-zA-Z]?(?:\s*[-–]\s*\d+)?)', 
        re.IGNORECASE
    )

    parts = article_pattern.split(body)

    current_article = " preamble or general provisions"
    current_text = ""

    for i, part in enumerate(parts):
        if article_pattern.match(part):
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
            current_text += part + "\n"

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
