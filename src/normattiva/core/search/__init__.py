"""Search catalog, FTS database, and query parsing."""

from .engine import (
    ActRecord,
    FTSDatabase,
    SearchCatalog,
    SearchEngine,
    get_last_search_stats,
    get_search_engine,
    index_collection_entries,
    load_manifest,
    warmup_search_index,
)
from .legal_query import LegalQueryHints, parse_legal_query

__all__ = [
    "ActRecord",
    "FTSDatabase",
    "LegalQueryHints",
    "SearchCatalog",
    "SearchEngine",
    "get_last_search_stats",
    "get_search_engine",
    "index_collection_entries",
    "load_manifest",
    "parse_legal_query",
    "warmup_search_index",
]