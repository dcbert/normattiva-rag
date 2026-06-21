# normattiva-rag

Self-hosted pipeline and MCP server for Italian legislation (Normattiva OpenData).

Processed acts are stored as **Markdown + YAML frontmatter** on disk. Search uses an in-memory metadata catalog plus a **SQLite FTS5 index** (`search.db`) for fast full-text queries over act bodies and articles.

## Quick Setup

```bash
git clone git@github.com:dcbert/normattiva-rag.git
cd normattiva-rag

./scripts/setup.sh init
./scripts/setup.sh local
./scripts/complete-data.sh --skip-ingest   # fixups + index on existing data
# or for a full first-time build:
./scripts/complete-data.sh                 # ingest all + fixups + index (hours)

./scripts/setup.sh mcp up
```

MCP endpoint: `http://localhost:8000/mcp` (open, no auth by default).

Run `./scripts/setup.sh --help` or `./scripts/complete-data.sh --help` for all commands.

## Complete Data (recommended)

Use **`scripts/complete-data.sh`** to build a production-ready corpus in one command. It orchestrates:

1. Ingest all collections (skip existing files)
2. Re-process priority collections (`Codici`, `DL e leggi di conversione`) with the consolidated-code parser
3. Fetch acts missing from bulk ZIP exports via API (e.g. Legge 220/2012)
4. Strip embedded bodies from `index.json` (metadata only)
5. Remove duplicate `__N.md` files
6. Rebuild the FTS search index (including per-article index)
7. Verify Codice Civile, Legge 220/2012, and smoke-search quality

```bash
./scripts/complete-data.sh                    # full pipeline
./scripts/complete-data.sh --update           # re-download ZIPs first
./scripts/complete-data.sh --skip-ingest      # fixups + index only (fast refresh)
./scripts/complete-data.sh --recover-truncated  # also recover 1MB-truncated XML (slow)
./scripts/complete-data.sh --docker           # run inside pipeline container
```

Equivalent via setup:

```bash
./scripts/setup.sh complete-data [--flags...]
```

Python module: `python -m normattiva.ingestion.complete_corpus --help`

## Setup Script

| Command | Description |
|---------|-------------|
| `./scripts/setup.sh init` | Create `data/` dirs and env files |
| `./scripts/setup.sh local` | Create `.venv` and install deps |
| `./scripts/setup.sh complete-data …` | Full corpus build (see above) |
| `./scripts/setup.sh local-mcp` | Run MCP over HTTP locally (port 8000) |
| `./scripts/setup.sh ingest …` | Run ingestion only via Docker |
| `./scripts/setup.sh build-index` | Rebuild SQLite FTS index |
| `./scripts/setup.sh recover-truncated` | Recover 1MB-truncated acts via API |
| `./scripts/setup.sh mcp up` | Start MCP container |
| `./scripts/setup.sh mcp up --tls` | MCP + Caddy HTTPS (set `MCP_DOMAIN` in `deploy/.env`) |
| `./scripts/setup.sh mcp down` | Stop MCP (+ Caddy if running) |

## Ingestion

Downloads Normattiva AKN ZIPs (cached in `data/raw/`), parses XML, and writes Markdown to `data/processed/`.

The AKN parser extracts **consolidated codes** (Codice Civile, CPC, etc.) from `<attachment>` elements — not only top-level `<article>` nodes. Re-ingest with `--no-skip-existing` to refresh codes after parser updates.

```bash
# Via setup script (Docker)
./scripts/setup.sh ingest --collection "Codici"
./scripts/setup.sh ingest --all
./scripts/setup.sh ingest --all --update          # re-download ZIPs
./scripts/setup.sh ingest --all

# Or locally
source .venv/bin/activate
python -m normattiva.ingestion.pipeline --collection "Codici" --no-skip-existing
python -m normattiva.ingestion.pipeline --all
```

Pipeline flags:

| Flag | Description |
|------|-------------|
| `--collection NAME` | Single collection (API name, e.g. `"Decreti Legislativi"`) |
| `--all` | All predefined collections (historical/repealed collections excluded by default; see below) |
| `--limit N` | Process only first N acts per collection |
| `--update` | Re-download ZIPs even if cached in `data/raw/` |
| `--no-skip-existing` | Overwrite canonical `.md` files (required to refresh consolidated codes) |
| `--exclude NAME …` | Skip extra collections when using `--all` |
| `--include NAME …` | Re-include a default-excluded collection |

**Excluded by default on `--all`** (not needed for current-law Q&A): `Atti normativi abrogati (in originale)`, `Regi decreti`, `DL decaduti`, `DL proroghe`, `Decreti legislativi luogotenenziali`, `Regi decreti legislativi`, `Leggi di ratifica`. Re-include with `--include "Regi decreti"` etc.
| `--tipo V\|O\|M` | Normattiva format type (default: auto / `V`) |

Maintenance utilities:

```bash
python -m normattiva.ingestion.fetch_missing_act --defaults     # API backfill for ZIP gaps
python -m normattiva.ingestion.strip_index_bodies                 # remove bodies from index.json
python -m normattiva.ingestion.build_search_index                 # rebuild search.db
python -m normattiva.ingestion.recover_truncated --collection DPR # 1MB-truncated XML via API
python -m normattiva.ingestion.cleanup_duplicates                 # remove duplicate __N.md files
python -m normattiva.ingestion.reorganize                         # migrate flat layout to hierarchical
```

## Search

Search is handled by `normattiva.core.search.engine`:

- **Metadata catalog** — loaded from `manifest.json` + per-collection `index.json`
- **FTS5 body index** — `data/processed/search.db` (`act_body_fts`)
- **Article index** — `act_article_fts` for `get_article` and precise retrieval
- **Legal query parsing** — detects `art. N`, `legge N/YYYY`, URNs, codice redazionale
- **Relevance boosting** — prefers `Codici` collection; penalizes abrogated originals

Rebuild the index after ingestion:

```bash
python -m normattiva.ingestion.build_search_index
python -m normattiva.ingestion.build_search_index --collection Codici
```

## MCP Server

**Local IDE clients** (Cursor, Claude Desktop) — stdio:

```bash
python -m normattiva.mcp.server
```

**Remote clients** (Grok over HTTP) — Streamable HTTP:

```bash
python -m normattiva.mcp.server --transport streamable-http --host 0.0.0.0 --port 8000
# or: ./scripts/setup.sh mcp up
```

### Connect Grok

```bash
grok mcp add --transport http normattiva http://YOUR_HOST:8000/mcp
```

Or in `~/.grok/config.toml`:

```toml
[mcp_servers.normattiva]
url = "http://YOUR_HOST:8000/mcp"
enabled = true
```

With HTTPS (`./scripts/setup.sh mcp up --tls`):

```toml
[mcp_servers.normattiva]
url = "https://mcp.yourdomain.com/mcp"
enabled = true
```

Verify: `grok mcp doctor normattiva`

Optional Bearer auth: set `MCP_API_TOKEN` in `deploy/.env` and add an `Authorization` header in Grok config.

### MCP Tools

| Tool | Description |
|------|-------------|
| `search_laws(query, limit, vigente_only, collection, after_date)` | Full-text search with legal-reference awareness |
| `get_law_by_urn(urn)` | Full law content by URN |
| `get_article(urn, article_num)` | Article text via article FTS index (falls back to markdown parse) |
| `list_collections()` | Ingested collections with act counts |
| `list_laws_in_collection(collection, limit, query, include_body)` | Browse collection metadata (`include_body=false` by default) |
| `find_amendments(urn, article_num)` | Placeholder (not yet implemented) |
| `get_status()` | Corpus stats, manifest, and search index status |

### Example queries (after complete-data)

| Query | Expected top results |
|-------|---------------------|
| `Codice civile condominio` | Codice Civile (RD 262/1942) |
| `amministratore di condominio obblighi revoca` | Codice Civile artt. 1129–1131 |
| `legge 220/2012 condominio` | Legge 11 dicembre 2012, n. 220 |
| `art. 1117 codice civile` | Codice Civile art. 1117 |
| `urn:nir:stato:regio.decreto:1942-03-16;262` | Full Codice Civile |

## VPS Deployment

```bash
# On the VPS
git clone git@github.com:dcbert/normattiva-rag.git
cd normattiva-rag

./scripts/setup.sh init
# Edit deploy/.env — set MCP_DOMAIN for HTTPS, adjust DATA_PATH if needed

./scripts/complete-data.sh --docker    # full corpus build (hours + disk space)
./scripts/setup.sh mcp up              # HTTP on port 8000
./scripts/setup.sh mcp up --tls        # HTTPS via Caddy + Let's Encrypt
```

Ensure DNS points to the VPS before using `--tls`.

## Data Layout

```
data/
  raw/                          # Cached Normattiva ZIP archives
  processed/
    manifest.json               # All collections summary
    search.db                   # SQLite FTS5 index (body + articles)
    Codici/
      index.json                # Metadata only (no embedded bodies)
      acts/
        stato/regio_decreto/1942/1942-03-16_n262.md
  cache/atto_detail/            # Cached Normattiva API responses
  ingestion_errors.jsonl        # Parse/download failures
```

Collection folder names are slugified from API names (`"Decreti Legislativi"` → `Decreti_Legislativi`).

## Project Structure

```
src/normattiva/           # Installable Python package (pip install -e .)
  config.py               # PROCESSED_DIR, RAW_DATA_DIR, RESOURCES_DIR
  core/
    search/engine.py      # Catalog, FTS5, search_articles, search_v2
    retrieval/            # Filesystem + law retrieval facades
    articles/             # Article parser v2 with offsets
    legal/                # Reference resolution, amendments, related norms
  ingestion/              # Download, parse, write Markdown, corpus orchestration
  mcp/                    # MCP server — 14 tools (stdio or HTTP)
  resources/              # legal_institutes.json
deploy/                   # Dockerfiles + compose files
scripts/                  # setup.sh, complete-data.sh
tests/unit/               # Unit tests (core, ingestion)
docs/                     # Architecture and getting-started guides
```

## Docker (manual)

If you prefer raw `docker compose` over the setup script:

```bash
cd deploy
cp .env.example .env   # or use ./scripts/setup.sh init

docker compose -f docker-compose.pipeline.yml run --rm --entrypoint python pipeline \
  -m normattiva.ingestion.complete_corpus

docker compose -f docker-compose.mcp.yml up -d --build
docker compose -f docker-compose.mcp.yml --profile tls up -d --build
```

See [docs/GETTING_STARTED.md](docs/GETTING_STARTED.md) and [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md) for more detail.