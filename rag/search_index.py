"""Optimized search over large legislation corpora (~200k acts).

Architecture (designed for low-RAM VPS):
  1. SearchCatalog — in-memory metadata from per-collection index.json (no glob).
  2. FTSDatabase — SQLite FTS5 body index (disk-backed, mmap-friendly).
  3. Hot path reads at most `limit` markdown files (snippets / URN lookup).
"""

from __future__ import annotations

import json
import logging
import os
import re
import sqlite3
import threading
import time
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path
from typing import Any, Dict, Iterable, List, Optional

import yaml
from tqdm import tqdm


PROCESSED_DIR = Path(os.getenv("PROCESSED_DIR", "./data/processed"))
MANIFEST_FILE = "manifest.json"
INDEX_FILE = "index.json"
SEARCH_DB_FILE = "search.db"

_FTS_TOKEN_RE = re.compile(r"[^\w]+", re.UNICODE)
_OR_SPLIT_RE = re.compile(r"\s+or\s+", re.IGNORECASE)
_SEARCH_STOPWORDS = frozenset({
    "a", "ad", "al", "alla", "alle", "allo", "ai", "agli", "all", "degli", "dei", "del",
    "della", "delle", "dello", "di", "da", "e", "ed", "o", "or", "il", "lo", "la", "le",
    "i", "gli", "un", "una", "uno", "in", "con", "su", "per", "tra", "fra", "che", "non",
})
LOG = logging.getLogger("normattiva.search")
_last_search_stats: Dict[str, Any] = {}
_search_stats_lock = threading.Lock()


def _format_search_kv(pairs: Dict[str, Any]) -> str:
    parts = []
    for key, value in pairs.items():
        if value is None:
            rendered = "—"
        elif isinstance(value, bool):
            rendered = "true" if value else "false"
        elif isinstance(value, (int, float)):
            rendered = str(value)
        elif isinstance(value, str) and (
            any(ch.isspace() for ch in value) or any(ch in '="' for ch in value)
        ):
            rendered = json.dumps(value, ensure_ascii=False)
        else:
            rendered = str(value)
        parts.append(f"{key}={rendered}")
    return " ".join(parts)


def _log_search(stats: Dict[str, Any]) -> None:
    from rag.log_context import get_call_id

    fields: Dict[str, Any] = {
        "query": stats.get("query"),
        "collection": stats.get("collection") or "—",
        "metadata_hits": stats.get("metadata_hits", 0),
        "fts_hits": stats.get("fts_hits", 0),
        "returned": stats.get("returned", 0),
        "metadata_ms": stats.get("metadata_ms", 0),
        "fts_ms": stats.get("fts_ms", 0),
        "snippet_ms": stats.get("snippet_ms", 0),
        "total_ms": stats.get("total_ms", 0),
    }
    call_id = get_call_id()
    if call_id:
        fields["id"] = call_id
    top_hits = stats.get("top_hits") or []
    if top_hits:
        fields["top"] = "; ".join(
            f"{hit.get('titolo') or '?'} (score={hit.get('score', '—')})"
            for hit in top_hits[:3]
        )
    LOG.info("search %s", _format_search_kv(fields))


@dataclass(frozen=True, slots=True)
class ActRecord:
    urn: str
    titolo: str
    tipo: str
    emettitore: str
    numero: Optional[str]
    data_emanazione: Optional[str]
    year: Optional[str]
    collection_slug: str
    collection_name: str
    file_path: str
    vigente: bool


def _parse_frontmatter_and_content(file_path: Path) -> Dict[str, Any]:
    try:
        content = file_path.read_text(encoding="utf-8")
        if content.startswith("---"):
            parts = content.split("---", 2)
            if len(parts) >= 3:
                frontmatter = yaml.safe_load(parts[1]) or {}
                body = parts[2].strip()
                return {**frontmatter, "body": body, "file_path": str(file_path)}
        return {"body": content, "file_path": str(file_path)}
    except Exception as exc:
        return {"error": str(exc), "file_path": str(file_path)}


def _normalize_bool(value: Any, default: bool = True) -> bool:
    if value is None:
        return default
    if isinstance(value, bool):
        return value
    if isinstance(value, str):
        return value.strip().lower() not in {"false", "0", "no", "n"}
    return bool(value)


def _collection_matches_record(record: ActRecord, collection: str) -> bool:
    needle = collection.lower()
    if needle in record.collection_slug.lower().replace("_", " "):
        return True
    if needle in record.collection_name.lower():
        return True
    return False


def _query_tokens(text: str, *, min_len: int = 2) -> List[str]:
    tokens = []
    for token in _FTS_TOKEN_RE.split(text.lower()):
        if len(token) < min_len or token in _SEARCH_STOPWORDS:
            continue
        tokens.append(token)
    return tokens


def _is_urn_query(query_lower: str) -> bool:
    return query_lower.startswith("urn:")


def _should_scan_metadata(query_lower: str, *, fts_available: bool) -> bool:
    """Full-catalog metadata scan is O(n); skip when FTS can answer body queries."""
    if _is_urn_query(query_lower):
        return True
    if not fts_available:
        return True
    tokens = _query_tokens(query_lower)
    # Short queries may target titles, law numbers, or tipo labels.
    return len(tokens) <= 2


def _should_use_fts(query_lower: str, *, fts_available: bool) -> bool:
    return fts_available and not _is_urn_query(query_lower)


def _score_metadata_match(query_lower: str, record: ActRecord) -> float:
    title = (record.titolo or "").lower()
    urn = (record.urn or "").lower()
    tipo = (record.tipo or "").lower()

    if query_lower.startswith("urn:"):
        if query_lower not in urn:
            return 0.0
        return 0.8

    tokens = _query_tokens(query_lower)
    if not tokens:
        return 0.0

    score = 0.0
    if len(tokens) == 1:
        token = tokens[0]
        if token in title:
            score += 0.6
        if token in urn:
            score += 0.5
        if token in tipo:
            score += 0.35
        if token == title:
            score += 0.3
        return score

    title_hits = sum(1 for token in tokens if token in title)
    urn_hits = sum(1 for token in tokens if token in urn)
    tipo_hits = sum(1 for token in tokens if token in tipo)
    if not (title_hits or urn_hits or tipo_hits):
        return 0.0

    if title_hits:
        score += 0.6 * (title_hits / len(tokens))
    if urn_hits:
        score += 0.5 * (urn_hits / len(tokens))
    if tipo_hits:
        score += 0.35 * (tipo_hits / len(tokens))
    return score


def _fts_group_expr(tokens: List[str]) -> Optional[str]:
    if not tokens:
        return None
    if len(tokens) == 1:
        return f'body : "{tokens[0]}"*'
    clauses = [f'body : "{token}"' for token in tokens[:-1]]
    clauses.append(f'body : "{tokens[-1]}"*')
    return " AND ".join(clauses)


def _fts_query(query: str) -> Optional[str]:
    """Build an FTS5 MATCH expression (token/prefix based, body column only)."""
    groups = [_query_tokens(part) for part in _OR_SPLIT_RE.split(query)]
    groups = [g for g in groups if g]
    if not groups:
        return None

    exprs = [expr for g in groups if (expr := _fts_group_expr(g))]
    if not exprs:
        return None
    if len(exprs) == 1:
        return exprs[0]
    return " OR ".join(f"({expr})" for expr in exprs)


class SearchCatalog:
    """In-memory act metadata loaded from manifest + index.json."""

    def __init__(self, processed_dir: Path = PROCESSED_DIR) -> None:
        self._processed_dir = processed_dir
        self._lock = threading.Lock()
        self._manifest_mtime: float = -1.0
        self._acts: List[ActRecord] = []
        self._by_urn: Dict[str, ActRecord] = {}
        self._collections: List[Dict[str, Any]] = []

    def _manifest_path(self) -> Path:
        return self._processed_dir / MANIFEST_FILE

    def ensure_loaded(self) -> None:
        manifest_path = self._manifest_path()
        mtime = manifest_path.stat().st_mtime if manifest_path.exists() else 0.0
        with self._lock:
            if mtime == self._manifest_mtime and self._acts:
                return
            self._reload(manifest_path)
            self._manifest_mtime = mtime

    def _reload(self, manifest_path: Path) -> None:
        acts: List[ActRecord] = []
        by_urn: Dict[str, ActRecord] = {}
        collections_meta: List[Dict[str, Any]] = []

        manifest = {}
        if manifest_path.exists():
            manifest = json.loads(manifest_path.read_text(encoding="utf-8"))

        raw_collections = manifest.get("collections") or {}
        if raw_collections:
            for slug, meta in sorted(raw_collections.items()):
                display_name = meta.get("display_name", slug)
                index_rel = meta.get("index_file", f"{slug}/{INDEX_FILE}")
                index_path = self._processed_dir / index_rel
                act_count = meta.get("act_count", 0)
                collections_meta.append({
                    "slug": slug,
                    "display_name": display_name,
                    "path": str(self._processed_dir / slug),
                    "act_count": act_count,
                    "formato_richiesta": meta.get("formato_richiesta"),
                    "index_file": str(index_path),
                })
                if not index_path.exists():
                    continue
                index = json.loads(index_path.read_text(encoding="utf-8"))
                collection_name = index.get("collection", display_name)
                collection_dir = index_path.parent
                for entry in index.get("acts", []):
                    urn = entry.get("urn")
                    rel_file = entry.get("file")
                    if not urn or not rel_file:
                        continue
                    record = ActRecord(
                        urn=urn,
                        titolo=entry.get("titolo") or "",
                        tipo=entry.get("tipo") or "",
                        emettitore=entry.get("emettitore") or "",
                        numero=entry.get("numero"),
                        data_emanazione=entry.get("data_emanazione"),
                        year=entry.get("year"),
                        collection_slug=slug,
                        collection_name=collection_name,
                        file_path=str(collection_dir / rel_file),
                        vigente=_normalize_bool(entry.get("vigente"), True),
                    )
                    acts.append(record)
                    by_urn[urn] = record
        elif self._processed_dir.exists():
            for entry in sorted(self._processed_dir.iterdir()):
                if not entry.is_dir() or entry.name.startswith("."):
                    continue
                index_path = entry / INDEX_FILE
                act_count = 0
                collection_name = entry.name.replace("_", " ")
                if index_path.exists():
                    index = json.loads(index_path.read_text(encoding="utf-8"))
                    act_count = index.get("act_count", len(index.get("acts", [])))
                    collection_name = index.get("collection", collection_name)
                collections_meta.append({
                    "slug": entry.name,
                    "display_name": collection_name,
                    "path": str(entry),
                    "act_count": act_count,
                    "formato_richiesta": None,
                    "index_file": str(index_path),
                })

        self._acts = acts
        self._by_urn = by_urn
        self._collections = collections_meta

    def list_collections(self) -> List[Dict[str, Any]]:
        self.ensure_loaded()
        return list(self._collections)

    @property
    def act_count(self) -> int:
        self.ensure_loaded()
        return len(self._acts)

    def get_by_urn(self, urn: str) -> Optional[ActRecord]:
        self.ensure_loaded()
        return self._by_urn.get(urn)

    def iter_acts(
        self,
        *,
        collection: Optional[str] = None,
        vigente_only: bool = True,
        after_date: Optional[str] = None,
    ) -> Iterable[ActRecord]:
        self.ensure_loaded()
        for record in self._acts:
            if vigente_only and not record.vigente:
                continue
            if collection and not _collection_matches_record(record, collection):
                continue
            if after_date:
                date = record.data_emanazione
                if date and date < after_date:
                    continue
            yield record

    def load_collection_index(self, collection: str) -> Optional[Dict[str, Any]]:
        collection_lower = collection.lower()
        self.ensure_loaded()
        for meta in self._collections:
            if (
                meta["slug"].lower() == collection_lower
                or meta["display_name"].lower() == collection_lower
            ):
                index_path = Path(meta["index_file"])
                if index_path.exists():
                    return json.loads(index_path.read_text(encoding="utf-8"))
        return None


class FTSDatabase:
    """SQLite FTS5 index for act body text."""

    SCHEMA_VERSION = 1

    def __init__(self, processed_dir: Path = PROCESSED_DIR) -> None:
        self._processed_dir = processed_dir
        self._db_path = processed_dir / SEARCH_DB_FILE
        self._lock = threading.Lock()
        self._read_conn: Optional[sqlite3.Connection] = None

    @property
    def db_path(self) -> Path:
        return self._db_path

    def exists(self) -> bool:
        return self._db_path.exists()

    def _connect(self) -> sqlite3.Connection:
        self._processed_dir.mkdir(parents=True, exist_ok=True)
        conn = sqlite3.connect(self._db_path, timeout=30.0)
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA journal_mode=WAL")
        conn.execute("PRAGMA synchronous=NORMAL")
        conn.execute("PRAGMA temp_store=MEMORY")
        conn.execute("PRAGMA mmap_size=268435456")  # 256 MiB
        conn.execute("PRAGMA cache_size=-8000")  # ~8 MiB page cache
        return conn

    def _read_connect(self) -> sqlite3.Connection:
        """Persistent read connection for hot search path."""
        if self._read_conn is None:
            self._read_conn = self._connect()
            self._read_conn.execute("PRAGMA cache_size=-32000")  # ~32 MiB page cache
        return self._read_conn

    def initialize(self) -> None:
        with self._lock:
            conn = self._connect()
            try:
                conn.execute(
                    """
                    CREATE TABLE IF NOT EXISTS meta (
                        key TEXT PRIMARY KEY,
                        value TEXT NOT NULL
                    )
                    """
                )
                conn.execute(
                    """
                    CREATE TABLE IF NOT EXISTS acts (
                        urn TEXT PRIMARY KEY,
                        collection_slug TEXT NOT NULL,
                        file_path TEXT NOT NULL,
                        titolo TEXT,
                        vigente INTEGER NOT NULL DEFAULT 1,
                        data_emanazione TEXT
                    )
                    """
                )
                conn.execute(
                    """
                    CREATE VIRTUAL TABLE IF NOT EXISTS act_body_fts USING fts5(
                        urn UNINDEXED,
                        body,
                        tokenize='unicode61 remove_diacritics 2'
                    )
                    """
                )
                conn.execute(
                    "CREATE INDEX IF NOT EXISTS idx_acts_collection ON acts(collection_slug)"
                )
                conn.execute(
                    """
                    INSERT OR REPLACE INTO meta(key, value) VALUES ('schema_version', ?)
                    """,
                    (str(self.SCHEMA_VERSION),),
                )
                conn.commit()
            finally:
                conn.close()

    @staticmethod
    def _delete_fts_urns(conn: sqlite3.Connection, urns: List[str]) -> None:
        """Bulk-delete FTS rows. Per-row DELETE is very slow on large indexes."""
        if not urns:
            return
        chunk_size = 500
        for offset in range(0, len(urns), chunk_size):
            chunk = urns[offset : offset + chunk_size]
            placeholders = ",".join("?" * len(chunk))
            conn.execute(
                f"DELETE FROM act_body_fts WHERE urn IN ({placeholders})",
                chunk,
            )

    def remove_collection(self, collection_slug: str) -> None:
        with self._lock:
            conn = self._connect()
            try:
                conn.execute(
                    """
                    DELETE FROM act_body_fts
                    WHERE urn IN (
                        SELECT urn FROM acts WHERE collection_slug = ?
                    )
                    """,
                    (collection_slug,),
                )
                conn.execute(
                    "DELETE FROM acts WHERE collection_slug = ?",
                    (collection_slug,),
                )
                conn.commit()
            finally:
                conn.close()

    def upsert_batch(
        self,
        rows: List[Dict[str, Any]],
        *,
        conn: Optional[sqlite3.Connection] = None,
        insert_only: bool = False,
    ) -> None:
        if not rows:
            return

        own_conn = conn is None
        if own_conn:
            self._lock.acquire()
            conn = self._connect()

        try:
            conn.executemany(
                """
                INSERT INTO acts(urn, collection_slug, file_path, titolo, vigente, data_emanazione)
                VALUES (:urn, :collection_slug, :file_path, :titolo, :vigente, :data_emanazione)
                ON CONFLICT(urn) DO UPDATE SET
                    collection_slug = excluded.collection_slug,
                    file_path = excluded.file_path,
                    titolo = excluded.titolo,
                    vigente = excluded.vigente,
                    data_emanazione = excluded.data_emanazione
                """,
                rows,
            )
            if not insert_only:
                self._delete_fts_urns(conn, [r["urn"] for r in rows])
            conn.executemany(
                "INSERT INTO act_body_fts(urn, body) VALUES (:urn, :body)",
                rows,
            )
            conn.commit()
        finally:
            if own_conn:
                conn.close()
                self._lock.release()

    def search(
        self,
        query: str,
        *,
        limit: int,
        vigente_only: bool = True,
        collection: Optional[str] = None,
        after_date: Optional[str] = None,
    ) -> List[Dict[str, Any]]:
        fts_q = _fts_query(query)
        if not fts_q or not self.exists():
            return []

        sql = [
            """
            SELECT
                a.urn,
                a.file_path,
                a.titolo,
                a.vigente,
                a.data_emanazione,
                a.collection_slug,
                snippet(act_body_fts, 1, '', '', '…', 24) AS snippet,
                bm25(act_body_fts) AS rank
            FROM act_body_fts
            JOIN acts a ON a.urn = act_body_fts.urn
            WHERE act_body_fts MATCH ?
            """,
        ]
        params: List[Any] = [fts_q]

        if vigente_only:
            sql.append("AND a.vigente = 1")
        if after_date:
            sql.append("AND (a.data_emanazione IS NULL OR a.data_emanazione >= ?)")
            params.append(after_date)
        if collection:
            sql.append("AND a.collection_slug = ?")
            params.append(collection)

        sql.append("ORDER BY rank LIMIT ?")
        params.append(max(limit * 4, limit))

        with self._lock:
            conn = self._read_connect()
            try:
                rows = conn.execute("\n".join(sql), params).fetchall()
            except sqlite3.OperationalError:
                return []

        results = []
        for row in rows:
            rank = row["rank"] or 0.0
            # bm25 returns negative values; smaller magnitude = better match.
            body_score = max(0.1, 0.4 + min(0.3, (-rank) * 0.05))
            results.append({
                "urn": row["urn"],
                "file_path": row["file_path"],
                "titolo": row["titolo"],
                "vigente": bool(row["vigente"]),
                "data": row["data_emanazione"],
                "collection_slug": row["collection_slug"],
                "snippet": row["snippet"] or "",
                "score": round(body_score, 3),
            })
        return results


class SearchEngine:
    """Unified search: metadata catalog + optional FTS body index."""

    def __init__(
        self,
        processed_dir: Path = PROCESSED_DIR,
        *,
        catalog: Optional[SearchCatalog] = None,
        fts: Optional[FTSDatabase] = None,
    ) -> None:
        self._processed_dir = processed_dir
        self.catalog = catalog or SearchCatalog(processed_dir)
        self.fts = fts or FTSDatabase(processed_dir)

    def _resolve_collection_slug(self, collection: Optional[str]) -> Optional[str]:
        if not collection:
            return None
        needle = collection.lower()
        for meta in self.catalog.list_collections():
            if meta["slug"].lower() == needle or meta["display_name"].lower() == needle:
                return meta["slug"]
        return collection

    def search(
        self,
        query: str,
        limit: int = 10,
        vigente_only: bool = True,
        collection: Optional[str] = None,
        after_date: Optional[str] = None,
    ) -> List[Dict[str, Any]]:
        query_lower = query.lower().strip()
        if not query_lower:
            return []

        t_total = time.perf_counter()
        collection_slug = self._resolve_collection_slug(collection)
        merged: Dict[str, Dict[str, Any]] = {}

        fts_index_available = self.fts.exists()
        use_fts = _should_use_fts(query_lower, fts_available=fts_index_available)
        metadata_hits = 0
        metadata_ms = 0.0

        if _is_urn_query(query_lower):
            exact = self.catalog.get_by_urn(query_lower)
            if exact is not None:
                merged[exact.urn] = {
                    "file_path": exact.file_path,
                    "urn": exact.urn,
                    "titolo": exact.titolo,
                    "tipo": exact.tipo,
                    "emettitore": exact.emettitore,
                    "year": exact.year,
                    "numero": exact.numero,
                    "data": exact.data_emanazione,
                    "vigente": exact.vigente,
                    "collection": exact.collection_name,
                    "score": 1.0,
                    "snippet": exact.titolo[:300] if exact.titolo else "",
                }

        if _should_scan_metadata(query_lower, fts_available=fts_index_available):
            t0 = time.perf_counter()
            for record in self.catalog.iter_acts(
                collection=collection_slug or collection,
                vigente_only=vigente_only,
                after_date=after_date,
            ):
                score = _score_metadata_match(query_lower, record)
                if score <= 0:
                    continue
                merged[record.urn] = {
                    "file_path": record.file_path,
                    "urn": record.urn,
                    "titolo": record.titolo,
                    "tipo": record.tipo,
                    "emettitore": record.emettitore,
                    "year": record.year,
                    "numero": record.numero,
                    "data": record.data_emanazione,
                    "vigente": record.vigente,
                    "collection": record.collection_name,
                    "score": round(score, 3),
                    "snippet": "",
                }
            metadata_hits = len(merged)
            metadata_ms = (time.perf_counter() - t0) * 1000

        fts_ms = 0.0
        t0 = time.perf_counter()
        fts_results: List[Dict[str, Any]] = []
        if use_fts:
            fts_results = self.fts.search(
                query,
                limit=limit,
                vigente_only=vigente_only,
                collection=collection_slug,
                after_date=after_date,
            )
        for hit in fts_results:
            urn = hit["urn"]
            if urn in merged:
                merged[urn]["score"] = round(merged[urn]["score"] + hit["score"], 3)
                if hit["snippet"]:
                    merged[urn]["snippet"] = hit["snippet"]
            else:
                record = self.catalog.get_by_urn(urn)
                merged[urn] = {
                    "file_path": hit["file_path"],
                    "urn": urn,
                    "titolo": hit["titolo"] or (record.titolo if record else None),
                    "tipo": record.tipo if record else None,
                    "emettitore": record.emettitore if record else None,
                    "year": record.year if record else None,
                    "numero": record.numero if record else None,
                    "data": hit["data"],
                    "vigente": hit["vigente"],
                    "collection": record.collection_name if record else hit["collection_slug"],
                    "score": hit["score"],
                    "snippet": hit["snippet"],
                }
        fts_hits = len(fts_results)
        fts_ms = (time.perf_counter() - t0) * 1000

        ranked = sorted(merged.values(), key=lambda item: item["score"], reverse=True)
        top = ranked[:limit]

        t0 = time.perf_counter()
        for item in top:
            if item.get("snippet"):
                continue
            titolo = (item.get("titolo") or "").lower()
            title_tokens = _query_tokens(query_lower)
            if title_tokens and any(token in titolo for token in title_tokens):
                item["snippet"] = (item.get("titolo") or "")[:300]
                continue
            path = Path(item["file_path"])
            if not path.exists():
                continue
            parsed = _parse_frontmatter_and_content(path)
            body = parsed.get("body", "")
            if body:
                item["snippet"] = body[:300] + ("..." if len(body) > 300 else "")

        snippet_ms = (time.perf_counter() - t0) * 1000
        total_ms = (time.perf_counter() - t_total) * 1000
        stats = {
            "query": query,
            "collection": collection_slug or collection,
            "metadata_hits": metadata_hits,
            "fts_hits": fts_hits,
            "returned": len(top),
            "metadata_ms": round(metadata_ms, 1),
            "fts_ms": round(fts_ms, 1),
            "snippet_ms": round(snippet_ms, 1),
            "total_ms": round(total_ms, 1),
            "top_hits": [
                {
                    "titolo": (item.get("titolo") or "")[:80],
                    "score": item.get("score"),
                    "collection": item.get("collection"),
                }
                for item in top[:3]
            ],
        }
        with _search_stats_lock:
            _last_search_stats.clear()
            _last_search_stats.update(stats)
        _log_search(stats)
        return top

    def get_file_by_urn(self, urn: str) -> Optional[Dict[str, Any]]:
        record = self.catalog.get_by_urn(urn)
        if not record:
            return None
        path = Path(record.file_path)
        if not path.exists():
            return None
        parsed = _parse_frontmatter_and_content(path)
        if "error" in parsed:
            return None
        parsed.setdefault("collection", record.collection_name)
        return parsed


@lru_cache(maxsize=1)
def get_search_engine(processed_dir: str = str(PROCESSED_DIR)) -> SearchEngine:
    return SearchEngine(Path(processed_dir))


def get_last_search_stats() -> Dict[str, Any]:
    """Return timing/result breakdown from the most recent SearchEngine.search call."""
    with _search_stats_lock:
        return dict(_last_search_stats)


def warmup_search_index(processed_dir: Path = PROCESSED_DIR) -> Dict[str, Any]:
    """Eager-load catalog + FTS so the first MCP search is not paying cold-start cost."""
    engine = get_search_engine(str(processed_dir))
    t0 = time.perf_counter()
    engine.catalog.ensure_loaded()
    catalog_ms = (time.perf_counter() - t0) * 1000
    fts_ms = 0.0
    fts_error: Optional[str] = None
    if engine.fts.exists():
        t1 = time.perf_counter()
        try:
            engine.fts.search("legge", limit=1)
            fts_ms = (time.perf_counter() - t1) * 1000
        except sqlite3.OperationalError as exc:
            fts_error = str(exc)
            LOG.warning("fts warmup failed: %s", exc)
    return {
        "acts": engine.catalog.act_count,
        "catalog_ms": round(catalog_ms, 1),
        "fts_ms": round(fts_ms, 1),
        "fts_available": engine.fts.exists() and fts_error is None,
        "fts_error": fts_error,
    }


def load_manifest(processed_dir: Path = PROCESSED_DIR) -> Dict[str, Any]:
    manifest_path = processed_dir / MANIFEST_FILE
    if not manifest_path.exists():
        return {}
    return json.loads(manifest_path.read_text(encoding="utf-8"))


def _fts_row_from_entry(
    collection_slug: str,
    collection_dir: Path,
    entry: Dict[str, Any],
) -> Optional[Dict[str, Any]]:
    rel_file = entry.get("file")
    urn = entry.get("urn")
    if not rel_file or not urn:
        return None

    body = entry.get("body")
    titolo = entry.get("titolo") or ""
    vigente = entry.get("vigente")
    data_emanazione = entry.get("data_emanazione")

    file_path = collection_dir / rel_file
    if body is None:
        if not file_path.exists():
            return None
        parsed = _parse_frontmatter_and_content(file_path)
        if "error" in parsed:
            return None
        body = parsed.get("body", "")
        titolo = titolo or parsed.get("titolo") or ""
        vigente = entry.get("vigente", parsed.get("vigente"))
        data_emanazione = data_emanazione or parsed.get("data_emanazione")
    elif not file_path.exists():
        return None

    return {
        "urn": urn,
        "collection_slug": collection_slug,
        "file_path": str(file_path),
        "titolo": titolo,
        "vigente": 1 if _normalize_bool(vigente, True) else 0,
        "data_emanazione": data_emanazione,
        "body": body,
    }


def index_collection_entries(
    collection_slug: str,
    collection_dir: Path,
    entries: List[Dict[str, Any]],
    *,
    fts: Optional[FTSDatabase] = None,
    batch_size: int = 200,
    replace_collection: bool = True,
    insert_only: bool = False,
    show_progress: bool = False,
) -> int:
    """Build/update FTS rows for one collection from index entries + markdown files."""
    db = fts or FTSDatabase(collection_dir.parent)
    db.initialize()
    if replace_collection:
        db.remove_collection(collection_slug)

    indexed = 0
    batch: List[Dict[str, Any]] = []
    progress: Optional[tqdm] = None
    if show_progress and entries:
        progress = tqdm(
            total=len(entries),
            desc="  Search index",
            unit="act",
            bar_format="{desc}: {percentage:3.0f}%|{bar}| {n_fmt}/{total_fmt} [{elapsed}<{remaining}, {rate_fmt}]",
            dynamic_ncols=True,
            leave=True,
        )

    with db._lock:
        conn = db._connect()
        try:
            for entry in entries:
                row = _fts_row_from_entry(collection_slug, collection_dir, entry)
                if row is not None:
                    batch.append(row)
                    if len(batch) >= batch_size:
                        db.upsert_batch(batch, conn=conn, insert_only=insert_only)
                        indexed += len(batch)
                        batch.clear()

                if progress is not None:
                    progress.update(1)

            if batch:
                db.upsert_batch(batch, conn=conn, insert_only=insert_only)
                indexed += len(batch)
        finally:
            conn.close()
            if progress is not None:
                progress.close()
    return indexed