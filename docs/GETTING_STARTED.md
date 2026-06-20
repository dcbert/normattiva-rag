# Getting Started

## Prerequisites

- Docker + Docker Compose (for containerized ingest/MCP)
- Python 3.11+ (for local development; 3.12+ recommended)
- Git
- Sufficient disk space for full ingest (~200k acts, tens of GB)

## Quick Setup (recommended)

```bash
git clone git@github.com:dcbert/normattiva-rag.git
cd normattiva-rag

./scripts/setup.sh init
./scripts/setup.sh local

# Fast path: try a single collection first
python -m ingestion.pipeline --collection "Codici" --no-skip-existing
python -m ingestion.build_search_index --collection Codici
./scripts/setup.sh local-mcp

# Production path: complete corpus in one command
./scripts/complete-data.sh
```

Check the MCP health endpoint: `curl http://localhost:8000/health`

## Complete Data Pipeline

**`scripts/complete-data.sh`** is the recommended way to build a searchable corpus. It runs all fixup steps that raw `--all` ingestion does not cover alone.

| Phase | What it does |
|-------|----------------|
| Ingest all | Download/process all collections (skips existing `.md`) |
| Reprocess priority | Force re-parse `Codici` and `DL e leggi di conversione` |
| Fetch missing acts | API backfill for acts absent from bulk ZIPs (e.g. L. 220/2012) |
| Strip index bodies | Keep `index.json` metadata-only (fixes list/browse timeouts) |
| Cleanup duplicates | Remove stale `__N.md` files |
| Rebuild FTS index | Full `search.db` rebuild with article-level index |
| Verify | Codice Civile size, Legge 220/2012, smoke search |

```bash
./scripts/complete-data.sh                      # full build
./scripts/complete-data.sh --update             # re-download ZIPs
./scripts/complete-data.sh --skip-ingest        # fixups + index only
./scripts/complete-data.sh --recover-truncated  # + 1MB-truncated API recovery (slow)
./scripts/complete-data.sh --docker             # run in pipeline container

# Equivalent
./scripts/setup.sh complete-data [--flags...]
python -m ingestion.complete_corpus --help
```

After a successful run, verification should report:

- Codice Civile markdown > 100 KB
- Legge 220/2012 present under `DL_e_leggi_di_conversione/`
- `Codici/index.json` without embedded `body` fields
- Smoke search returns Codice Civile for condominium queries

## Setup Script Reference

```bash
./scripts/setup.sh init                              # dirs + .env files
./scripts/setup.sh local                             # .venv + pip install
./scripts/setup.sh complete-data [args...]           # full corpus build
./scripts/setup.sh local-mcp                         # MCP on :8000 (no Docker)

./scripts/setup.sh ingest --collection "Codici"      # single collection (Docker)
./scripts/setup.sh ingest --all                      # all collections
./scripts/setup.sh ingest --all --update             # re-download ZIPs
./scripts/setup.sh build-index [--collection NAME]   # rebuild search.db only
./scripts/setup.sh recover-truncated --collection X  # 1MB-truncated XML via API

./scripts/setup.sh mcp up                            # start MCP container
./scripts/setup.sh mcp up --tls                      # MCP + Caddy HTTPS
./scripts/setup.sh mcp down
./scripts/setup.sh mcp logs
```

## Local Development (no Docker)

```bash
./scripts/setup.sh init
./scripts/setup.sh local
source .venv/bin/activate

# Ingest and index
python -m ingestion.pipeline --collection "Codici" --no-skip-existing
python -m ingestion.build_search_index --collection Codici

# Or use the complete pipeline
python -m ingestion.complete_corpus --skip-ingest   # if --all already ran

# MCP
python -m normattiva_mcp.server                      # stdio for IDE clients
python -m normattiva_mcp.server --transport streamable-http --host 0.0.0.0 --port 8000
```

## Environment Variables

Root `.env` (local Python):

| Variable | Default | Description |
|----------|---------|-------------|
| `RAW_DATA_DIR` | `./data/raw` | Cached Normattiva ZIPs |
| `PROCESSED_DIR` | `./data/processed` | Markdown output + `search.db` |
| `DATA_DIR` | `./data` | Parent dir (errors log, API cache) |
| `NORMATTIVA_API_BASE` | Normattiva API URL | API endpoint |
| `SKIP_SEARCH_INDEX` | unset | Set to `1` to skip FTS updates during ingest |
| `MCP_TRANSPORT` | `stdio` | `stdio`, `sse`, or `streamable-http` |
| `MCP_HOST` / `MCP_PORT` | `127.0.0.1` / `8000` | HTTP bind address |
| `MCP_API_TOKEN` | unset | Optional Bearer auth |

`deploy/.env` (Docker):

| Variable | Description |
|----------|-------------|
| `DATA_PATH` | Host path mounted as `/data` (pipeline) |
| `PROCESSED_DATA_PATH` | Host path mounted read-only for MCP |
| `MCP_PORT` | Exposed MCP port (default `8000`) |
| `MCP_DOMAIN` | Domain for Caddy TLS |
| `MCP_PUBLIC_URL` | Public URL for auth metadata |
| `MCP_API_TOKEN` | Optional Bearer auth |
| `TRUNCATED_FALLBACK_WORKERS` | Parallel workers for API recovery (default `4`) |

`./scripts/setup.sh init` creates both env files with sensible defaults pointing at `./data`.

## Ingestion

Collection names match the Normattiva API (with spaces), e.g. `"Codici"`, `"Decreti Legislativi"`, `"Regi decreti"`.

```bash
python -m ingestion.pipeline --collection "Codici"
python -m ingestion.pipeline --all
python -m ingestion.pipeline --all --update
python -m ingestion.pipeline --collection "Codici" --no-skip-existing
python -m ingestion.pipeline --all --exclude "Regi decreti" --limit 100
```

By default:

- ZIPs are reused from `data/raw/` (use `--update` to re-download)
- Existing `.md` files are skipped (use `--no-skip-existing` to overwrite canonical paths)

### Consolidated codes (Codice Civile, CPC, …)

Normattiva stores consolidated code text in AKN `<attachment>` elements. The parser extracts these automatically. After parser updates, always re-ingest codes:

```bash
python -m ingestion.pipeline --collection "Codici" --no-skip-existing
python -m ingestion.build_search_index --collection Codici
```

### Acts missing from ZIP exports

Some acts (e.g. Legge 220/2012) are absent from bulk ZIPs. Fetch them via API:

```bash
python -m ingestion.fetch_missing_act --defaults
python -m ingestion.fetch_missing_act --codice 012G0241 --data-gu 2012-12-17 \
  --collection "DL e leggi di conversione" --urn urn:nir:stato:legge:2012-12-11;220
```

Errors are logged to `data/ingestion_errors.jsonl`.

## Search Index

The FTS index is built automatically at the end of each collection ingest, or manually:

```bash
python -m ingestion.build_search_index                 # all collections
python -m ingestion.build_search_index --collection Codici
```

The index lives at `data/processed/search.db` and includes:

- `act_body_fts` — full act body text
- `act_article_fts` — per-article chunks for `get_article`

## Maintenance

```bash
python -m ingestion.strip_index_bodies          # remove bodies from all index.json files
python -m ingestion.cleanup_duplicates          # remove duplicate __N.md files
python -m ingestion.recover_truncated --collection DPR   # 1MB-truncated XML (slow)
python -m ingestion.reorganize                  # migrate flat acts/ to hierarchical layout
```

## Tests

```bash
source .venv/bin/activate
python -m unittest tests.test_akn_parser tests.test_legal_query tests.test_search_index -v
```

## MCP + Grok

Open endpoint (default):

```bash
grok mcp add --transport http normattiva http://YOUR_HOST:8000/mcp
grok mcp doctor normattiva
```

With optional auth (`MCP_API_TOKEN` set):

```toml
[mcp_servers.normattiva]
url = "https://mcp.yourdomain.com/mcp"
enabled = true

[mcp_servers.normattiva.headers]
Authorization = "Bearer ${NORMATTIVA_MCP_TOKEN}"
```

### Tool tips

- `search_laws("art. 1117 codice civile")` — legal references are parsed and boosted
- `search_laws("condominio", collection="Codici")` — restrict to codes collection
- `list_laws_in_collection("Codici")` — fast metadata browse (no embedded bodies)
- `get_article("urn:nir:stato:regio.decreto:1942-03-16;262", "1129")` — article via FTS index

## Docker (manual)

```bash
cd deploy
# deploy/.env is created by ./scripts/setup.sh init

# Complete corpus build
docker compose -f docker-compose.pipeline.yml run --rm --entrypoint python pipeline \
  -m ingestion.complete_corpus

# Single collection ingest
docker compose -f docker-compose.pipeline.yml run --rm pipeline --collection "Codici"

docker compose -f docker-compose.mcp.yml up -d --build
docker compose -f docker-compose.mcp.yml --profile tls up -d --build
```