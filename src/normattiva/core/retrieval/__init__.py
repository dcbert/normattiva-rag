"""Filesystem and law retrieval facades for MCP tools."""

from .filesystem import (
    get_act_metadata,
    get_article_by_urn,
    get_file_by_urn,
    list_act_articles,
    list_ingested_collections,
    load_collection_index,
    load_manifest,
    search_articles,
    search_filesystem,
    search_laws_v2,
    warmup_search_index,
)
from .law import get_consolidated_article, retrieve_law, retrieve_law_article

__all__ = [
    "get_act_metadata",
    "get_article_by_urn",
    "get_consolidated_article",
    "get_file_by_urn",
    "list_act_articles",
    "list_ingested_collections",
    "load_collection_index",
    "load_manifest",
    "retrieve_law",
    "retrieve_law_article",
    "search_articles",
    "search_filesystem",
    "search_laws_v2",
    "warmup_search_index",
]