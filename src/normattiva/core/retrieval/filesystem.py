"""Filesystem-based search over saved Markdown + YAML frontmatter files."""

from __future__ import annotations

from pathlib import Path
from typing import Any, Dict, List, Optional

from normattiva.config import PROCESSED_DIR
from normattiva.core.search.engine import get_search_engine, load_manifest as _load_manifest


def _engine(processed_dir: Optional[Path] = None):
    return get_search_engine(str(processed_dir or PROCESSED_DIR))


def list_ingested_collections() -> List[Dict[str, Any]]:
    """Return collection metadata from manifest.json, with directory fallback."""
    return _engine().catalog.list_collections()


def load_collection_index(collection: str) -> Optional[Dict[str, Any]]:
    """Load index.json for a collection (by slug or display name)."""
    return _engine().catalog.load_collection_index(collection)


def load_manifest(processed_dir: Path = PROCESSED_DIR) -> Dict[str, Any]:
    """Load global manifest.json."""
    return _load_manifest(processed_dir)


def search_filesystem(
    query: str,
    limit: int = 10,
    vigente_only: bool = True,
    collection: Optional[str] = None,
    after_date: Optional[str] = None,
) -> List[Dict[str, Any]]:
    """Search over saved .md files using the optimized catalog + FTS index."""
    return _engine().search(
        query=query,
        limit=limit,
        vigente_only=vigente_only,
        collection=collection,
        after_date=after_date,
    )


def search_laws_v2(
    query: str,
    limit: int = 10,
    vigente_only: bool = True,
    collection: Optional[str] = None,
    after_date: Optional[str] = None,
) -> Dict[str, Any]:
    """Search with legal-query preprocessing and structured response."""
    return _engine().search_v2(
        query=query,
        limit=limit,
        vigente_only=vigente_only,
        collection=collection,
        after_date=after_date,
    )


def search_articles(
    query: str,
    limit: int = 10,
    vigente_only: bool = True,
    collection: Optional[str] = None,
) -> List[Dict[str, Any]]:
    """Search per-article FTS index."""
    return _engine().search_articles(
        query=query,
        limit=limit,
        vigente_only=vigente_only,
        collection=collection,
    )


def get_file_by_urn(urn: str) -> Optional[Dict[str, Any]]:
    """Find and return a full document by its URN (O(1) index lookup)."""
    return _engine().get_file_by_urn(urn)


def get_article_by_urn(urn: str, article_num: str) -> Optional[Dict[str, Any]]:
    """Return one article from an act by URN."""
    return _engine().get_article(urn, article_num)


def list_act_articles(urn: str) -> List[Dict[str, Any]]:
    """List all articles parsed/indexed for an act."""
    return _engine().act_articles(urn)


def get_act_metadata(urn: str) -> Optional[Dict[str, Any]]:
    """Return act metadata without full body text."""
    record = _engine().catalog.get_by_urn(urn)
    if not record:
        return None
    return {
        "urn": record.urn,
        "titolo": record.titolo,
        "tipo": record.tipo,
        "emettitore": record.emettitore,
        "numero": record.numero,
        "data_emanazione": record.data_emanazione,
        "year": record.year,
        "codice_redazionale": record.codice_redazionale,
        "collection": record.collection_name,
        "collection_slug": record.collection_slug,
        "file_path": record.file_path,
        "vigente": record.vigente,
    }


def warmup_search_index(processed_dir: Path = PROCESSED_DIR) -> Dict[str, Any]:
    """Eager-load catalog + FTS so the first MCP search avoids cold-start cost."""
    from normattiva.core.search.engine import warmup_search_index as _warmup

    return _warmup(processed_dir)