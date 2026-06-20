# Architecture Overview

## Components

### 1. Ingestion (`src/normattiva/ingestion/`)

| Module | Role |
|--------|------|
| `normattiva_client.py` | Normattiva OpenData API — list collections, download ZIPs, `dettaglio-atto` |
| `akn_parser.py` | Parse Akoma Ntoso 3.0 XML (base64 payloads, consolidated `<attachment>` codes) |
| `pipeline.py` | Orchestrator — ZIP → Markdown, manifest/index updates, incremental FTS |
| `complete_corpus.py` | End-to-end corpus build (ingest + fixups + verify) |
| `fetch_missing_act.py` | API backfill for acts missing from bulk ZIP exports |
| `truncated_recovery.py` | Recover 1MB-truncated ZIP members via API |
| `truncated_fallback.py` | Parse `dettaglio-atto` HTML responses |
| `validate.py` | Post-parse completeness checks for consolidated codes |
| `strip_index_bodies.py` | Remove embedded bodies from `index.json` |
| `build_search_index.py` | Full FTS rebuild CLI |
| `paths.py` | Hierarchical filesystem layout; `resolve_act_path(overwrite=…)` |
| `collections.py` | Merge API collection metadata |
| `chunker.py` | Article splitting from plain text / markdown |
| `cleanup_duplicates.py` | Remove duplicate `__N.md` filenames |
| `reorganize.py` | Migrate legacy flat layout to hierarchical paths |

#### Consolidated code parsing

Royal-decree consolidated codes (Codice Civile RD 262/1942, CPC RD 1443/1940, etc.) store the operative text in thousands of AKN `<attachment>` elements, not in top-level `<article>` nodes. `akn_parser.py` detects this layout and extracts articles from attachment bodies.

Validation in `validate.py` flags codes that parse with suspiciously little text. Re-ingest with `--no-skip-existing` after parser changes.

#### Index metadata

`index.json` stores **metadata only** (URN, title, file path, codice redazionale, aliases). Full text lives in `.md` files and `search.db`. This keeps `list_laws_in_collection` fast.

### 2. Data (`data/`)

```
data/
  raw/<CollectionSlug>_AKN_<V|O|M>.zip
  cache/atto_detail/              # Cached dettaglio-atto API responses
  processed/
    manifest.json                 # Global collection summary
    search.db                     # SQLite FTS5 (body + articles)
    <CollectionSlug>/
      index.json                  # Per-collection act metadata
      acts/<emettitore>/<tipo>/<year>/<date>_n<numero>.md
  ingestion_errors.jsonl
```

Incremental behaviour:

- ZIPs cached in `data/raw/` (re-download with `--update`)
- Existing Markdown skipped by default (`--no-skip-existing` overwrites canonical paths)
- Per-collection `index.json` + global `manifest.json` updated on each run
- FTS index updated incrementally per collection; full rebuild via `build_search_index`

### 3. Core (`src/normattiva/core/`)

| Module | Role |
|--------|------|
| `search/engine.py` | `SearchCatalog`, `FTSDatabase` (schema v3), `SearchEngine`, `search_articles`, `search_v2` |
| `search/legal_query.py` | Parse Italian legal references in queries |
| `retrieval/filesystem.py` | MCP-facing facade over `SearchEngine` |
| `retrieval/law.py` | Article/act retrieval, pagination, consolidated text |
| `articles/parser.py` | Article parsing with byte offsets (file-first) |
| `articles/completeness.py` | Completeness validation for retrieved articles |
| `legal/amendments.py` | Amendment extraction + SQLite lookup |
| `legal/reference.py` | Resolve natural-language legal references |
| `legal/related.py` | Related norms from `resources/legal_institutes.json` |
| `schema.py` | Unified JSON response envelope for MCP tools |
| `config.py` | `PROCESSED_DIR`, `RAW_DATA_DIR`, `RESOURCES_DIR` |

#### Search architecture (low-RAM VPS design)

1. **SearchCatalog** — loads `manifest.json` + per-collection `index.json` into memory (`ActRecord` list + URN map). No filesystem glob.

2. **FTSDatabase** — SQLite FTS5 on disk:
   - `acts` — metadata mirror (URN, collection, file path, vigente)
   - `act_body_fts` — full act body (BM25 ranking)
   - `act_article_fts` — per-article full text (FTS + `get_article` validation)
   - `act_articles` — article index with byte offsets
   - `amendments` — extracted amendment graph

3. **SearchEngine.search()** — merges three signals:
   - URN / legal-reference exact match (from `legal_query.py`)
   - Metadata title/URN scan (for short queries and legal references)
   - FTS body search (with relaxed OR-matching for 4+ token queries)

4. **Relevance boosting** — `Codici` collection and Codice Civile titles score higher; `Atti_normativi_abrogati_(in_originale)` penalized when `vigente_only=true`.

Hot path reads at most `limit` markdown files (snippet fill-in only).

### 4. MCP Server (`src/normattiva/mcp/`)

| File | Role |
|------|------|
| `server.py` | Entry point — stdio or HTTP transport (`normattiva-mcp` CLI) |
| `tools.py` | 14 tool definitions wired to `core.retrieval` |
| `auth.py` | Optional static Bearer token verifier |
| `observability.py` | Request/tool logging |

Transports:

- **stdio** — local IDE clients (Cursor, Claude Desktop)
- **streamable-http** — remote clients (Grok) at `/mcp`
- **sse** — also supported, not used by default

Health check at `/health` (no auth required).

#### MCP Tools

| Tool | Backend |
|------|---------|
| `search_laws` | `SearchEngine.search_v2()` — acts + articles |
| `search_articles` | `FTSDatabase.search_articles()` |
| `get_law_by_urn` | Paginated modes: metadata / summary / articles / full |
| `get_article` | File-first parser + completeness checks |
| `list_articles` / `get_articles` | `act_articles` index + batch retrieval |
| `get_consolidated_article` | Vigente code text + amendment history |
| `find_amendments` | `amendments` SQLite table |
| `get_related_norms` | `resources/legal_institutes.json` + amendments |
| `resolve_legal_reference` | `core.legal.reference` |
| `get_act_metadata` | Fast metadata without body |
| `list_collections` | `manifest.json` |
| `list_laws_in_collection` | `index.json` |
| `get_status` | Manifest + `search.db` + ingestion warnings |

### 5. Deployment (`deploy/` + `scripts/`)

| File | Role |
|------|------|
| `docker-compose.pipeline.yml` | One-shot ingestion container |
| `docker-compose.mcp.yml` | Long-running MCP server (+ optional Caddy TLS) |
| `Dockerfile` | MCP image |
| `Dockerfile.pipeline` | Lightweight ingestion image |
| `scripts/setup.sh` | Init, ingest, MCP lifecycle, `complete-data` |
| `scripts/complete-data.sh` | One-command corpus build wrapper |

### 6. Tests (`tests/`)

| File | Covers |
|------|--------|
| `test_akn_parser.py` | Consolidated Codice Civile attachment extraction |
| `test_legal_query.py` | URN / legge / codice civile reference parsing |
| `test_search_index.py` | FTS relaxation, collection boosting |

## Data Flow

```
Normattiva OpenData API
    ↓ download ZIP (cached in data/raw/)
AKN XML parser (incl. attachment extraction for consolidated codes)
    ↓ convert to Markdown + YAML frontmatter
data/processed/<Collection>/acts/...
    ↓ update index.json (metadata) + manifest.json
    ↓ incremental FTS upsert → search.db
    ↓ optional: fetch_missing_act (API backfill)
    ↓ optional: recover_truncated (1MB XML via API)
MCP tools ← filesystem_search.py ← SearchEngine
    ↓
Grok / Cursor / Claude
```

### Complete corpus pipeline (`complete_corpus.py`)

```
1. ingest --all (skip existing)
2. reprocess Codici + DL e leggi di conversione (--no-skip-existing)
3. fetch_missing_act --defaults
4. [optional] recover_truncated per collection
5. strip_index_bodies
6. cleanup_duplicates
7. build_search_index (full rebuild)
8. verify (CC size, L. 220/2012, smoke search)
```

## VPS Topology

```
Internet
    ↓ (optional TLS via Caddy)
normattiva-mcp container :8000
    ↓ read-only mount
/data/processed  ←  host volume (DATA_PATH/processed)
                     includes search.db

pipeline container (on-demand)
    ↓ read-write mount
/data  ←  host volume (raw ZIPs + processed + cache)
```

## Known Data Gaps and Mitigations

| Issue | Mitigation |
|-------|------------|
| Consolidated codes empty in old ingests | Re-run `--no-skip-existing` on `Codici`; attachment parser |
| Acts missing from bulk ZIPs | `fetch_missing_act.py` via `dettaglio-atto` API |
| 1MB-truncated XML in ZIP exports | `recover_truncated.py` (per collection, slow) |
| `index.json` bloat / list timeouts | `strip_index_bodies.py`; bodies only in `.md` + FTS |
| Duplicate `__N.md` files | `cleanup_duplicates.py`; `resolve_act_path(overwrite=True)` |

## Future Extensions

- Amendment graph (`find_amendments`) using Normattiva cross-references
- Embeddings / semantic search layer on top of article chunks
- REST API
- Scheduled incremental sync (`complete-data.sh --skip-ingest` via cron)