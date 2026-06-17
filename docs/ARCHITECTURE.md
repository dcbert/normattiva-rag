# Architecture Overview

## Components

### 1. Ingestion (`ingestion/`)

| Module | Role |
|--------|------|
| `normattiva_client.py` | Normattiva OpenData API — list collections, download ZIPs |
| `akn_parser.py` | Parse Akoma Ntoso 3.0 XML (incl. base64-encoded members) |
| `pipeline.py` | Orchestrator — ZIP → Markdown, manifest/index updates |
| `paths.py` | Hierarchical filesystem layout helpers |
| `collections.py` | Merge API collection metadata |
| `reorganize.py` | Migrate legacy flat layout to hierarchical paths |
| `cleanup_duplicates.py` | Fix duplicate `__N.md` filenames from failed runs |
| `chunker.py` | Article chunking utility (not used by MCP search yet) |

### 2. Data (`data/`)

Filesystem-only — no database.

```
data/
  raw/<CollectionSlug>_AKN_<V|O|M>.zip
  processed/
    manifest.json
    <CollectionSlug>/
      index.json
      acts/<emettitore>/<tipo>/<year>/<date>_n<numero>.md
  ingestion_errors.jsonl
```

Incremental behaviour:
- ZIPs cached in `data/raw/` (re-download with `--update`)
- Existing Markdown skipped by default (`--no-skip-existing` to override)
- Per-collection `index.json` + global `manifest.json` updated on each run

### 3. Search (`rag/`)

`filesystem_search.py` — scans Markdown frontmatter and body text, reads `manifest.json` and per-collection `index.json` for fast navigation.

### 4. MCP Server (`normattiva_mcp/`)

| File | Role |
|------|------|
| `server.py` | Entry point — stdio or HTTP transport |
| `tools.py` | Tool definitions wired to `rag/filesystem_search` |
| `auth.py` | Optional static Bearer token verifier |

Transports:
- **stdio** — local IDE clients (Cursor, Claude Desktop)
- **streamable-http** — remote clients (Grok) at `/mcp`
- **sse** — also supported, not used by default

Health check at `/health` (no auth required).

#### MCP Tools

- `search_laws` — full-text search with filters (`vigente_only`, `collection`, `after_date`)
- `get_law_by_urn` — full document by canonical URN
- `get_article` — extract article text from a law
- `list_collections` — ingested collections with counts
- `list_laws_in_collection` — browse via `index.json`
- `find_amendments` — placeholder
- `get_status` — corpus statistics and layout info

### 5. Deployment (`deploy/` + `scripts/`)

| File | Role |
|------|------|
| `docker-compose.pipeline.yml` | One-shot ingestion container |
| `docker-compose.mcp.yml` | Long-running MCP server (+ optional Caddy TLS) |
| `Dockerfile` | MCP image |
| `Dockerfile.pipeline` | Lightweight ingestion image |
| `scripts/setup.sh` | Init, ingest, and MCP lifecycle helper |

## Data Flow

```
Normattiva API
    ↓ download ZIP (cached in data/raw/)
AKN XML parser
    ↓ convert to Markdown + YAML frontmatter
data/processed/<Collection>/acts/...
    ↓ update index.json + manifest.json
MCP tools ← filesystem_search.py
    ↓
Grok / Cursor / Claude
```

## VPS Topology

```
Internet
    ↓ (optional TLS via Caddy)
normattiva-mcp container :8000
    ↓ read-only mount
/data/processed  ←  host volume (DATA_PATH/processed)

pipeline container (on-demand)
    ↓ read-write mount
/data  ←  host volume (raw ZIPs + processed Markdown)
```

## Future Extensions

- Amendment graph (`find_amendments`)
- Embeddings / semantic search layer
- REST API
- Scheduled incremental sync (cron)