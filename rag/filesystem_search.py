"""Filesystem-based search over saved Markdown + YAML frontmatter files."""

import os
from pathlib import Path
from typing import Any, Dict, List, Optional

from rag.search_index import (
    PROCESSED_DIR,
    get_search_engine,
    load_manifest,
    warmup_search_index,
)


def list_ingested_collections() -> List[Dict[str, Any]]:
    """Return collection metadata from manifest.json, with directory fallback."""
    return get_search_engine(str(PROCESSED_DIR)).catalog.list_collections()


def load_collection_index(collection: str) -> Optional[Dict[str, Any]]:
    """Load index.json for a collection (by slug or display name)."""
    return get_search_engine(str(PROCESSED_DIR)).catalog.load_collection_index(collection)


def search_filesystem(
    query: str,
    limit: int = 10,
    vigente_only: bool = True,
    collection: Optional[str] = None,
    after_date: Optional[str] = None,
) -> List[Dict[str, Any]]:
    """Search over saved .md files using the optimized catalog + FTS index."""
    return get_search_engine(str(PROCESSED_DIR)).search(
        query=query,
        limit=limit,
        vigente_only=vigente_only,
        collection=collection,
        after_date=after_date,
    )


def get_file_by_urn(urn: str) -> Optional[Dict[str, Any]]:
    """Find and return a full document by its URN (O(1) index lookup)."""
    return get_search_engine(str(PROCESSED_DIR)).get_file_by_urn(urn)


def get_article_by_urn(urn: str, article_num: str) -> Optional[Dict[str, Any]]:
    """Return one article from an act by URN."""
    return get_search_engine(str(PROCESSED_DIR)).get_article(urn, article_num)