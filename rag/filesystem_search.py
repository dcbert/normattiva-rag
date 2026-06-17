"""Filesystem-based search over saved Markdown + YAML frontmatter files.

This allows the MCP server (and future RAG) to search directly on disk
without requiring a vector database initially.
"""

import os
import re
from pathlib import Path
from typing import List, Dict, Any, Optional
import yaml
from glob import glob


PROCESSED_DIR = Path(os.getenv("PROCESSED_DIR", "./data/processed"))


def _parse_frontmatter_and_content(file_path: Path) -> Dict[str, Any]:
    """Parse YAML frontmatter + Markdown content from a file."""
    try:
        content = file_path.read_text(encoding="utf-8")
        if content.startswith("---"):
            parts = content.split("---", 2)
            if len(parts) >= 3:
                frontmatter = yaml.safe_load(parts[1]) or {}
                body = parts[2].strip()
                return {**frontmatter, "body": body, "file_path": str(file_path)}
        # Fallback if no frontmatter
        return {"body": content, "file_path": str(file_path)}
    except Exception as e:
        return {"error": str(e), "file_path": str(file_path)}


def search_filesystem(
    query: str,
    limit: int = 10,
    vigente_only: bool = True,
    collection: Optional[str] = None,
    after_date: Optional[str] = None,
) -> List[Dict[str, Any]]:
    """
    Search over the saved .md files in data/processed/.

    Simple but effective implementation:
    - Metadata filtering (vigente, collection, date)
    - Keyword search in title + body
    - Basic relevance scoring
    """
    results = []
    query_lower = query.lower()

    # Find all markdown files
    pattern = str(PROCESSED_DIR / "**" / "*.md")
    md_files = glob(pattern, recursive=True)

    for file_path in md_files:
        parsed = _parse_frontmatter_and_content(Path(file_path))

        if "error" in parsed:
            continue

        # === Metadata Filters ===
        if vigente_only and not parsed.get("vigente", True):
            continue

        if collection:
            file_collection = Path(file_path).parent.name
            if collection.lower() not in file_collection.lower():
                continue

        if after_date:
            date = parsed.get("data_emanazione") or parsed.get("data")
            if date and date < after_date:
                continue

        # === Keyword Search ===
        title = (parsed.get("titolo") or "").lower()
        body = parsed.get("body", "").lower()

        title_match = query_lower in title
        body_match = query_lower in body

        if not (title_match or body_match):
            continue

        # Simple relevance score
        score = 0.0
        if title_match:
            score += 0.6
        if body_match:
            score += 0.4

        # Boost exact matches in title
        if query_lower == title:
            score += 0.3

        result = {
            "file_path": parsed["file_path"],
            "urn": parsed.get("urn"),
            "titolo": parsed.get("titolo"),
            "tipo": parsed.get("tipo"),
            "data": parsed.get("data_emanazione") or parsed.get("data"),
            "vigente": parsed.get("vigente", True),
            "score": round(score, 3),
            "snippet": parsed.get("body", "")[:300] + "..." if parsed.get("body") else "",
            "collection": Path(file_path).parent.name,
        }
        results.append(result)

    # Sort by score descending
    results.sort(key=lambda x: x["score"], reverse=True)
    return results[:limit]


def get_file_by_urn(urn: str) -> Optional[Dict[str, Any]]:
    """Find and return a full document by its URN."""
    pattern = str(PROCESSED_DIR / "**" / "*.md")
    for file_path in glob(pattern, recursive=True):
        parsed = _parse_frontmatter_and_content(Path(file_path))
        if parsed.get("urn") == urn:
            return parsed
    return None
