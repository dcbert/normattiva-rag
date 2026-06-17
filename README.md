# normattiva-rag

Self-hosted pipeline and MCP server for Italian legislation (Normattiva OpenData).

Processed acts are stored as **Markdown + YAML frontmatter** on disk. The MCP server searches directly over these files — no database required.

## Quick Setup

```bash
git clone git@github.com:dcbert/normattiva-rag.git
cd normattiva-rag

./scripts/setup.sh init
./scripts/setup.sh ingest --collection "Codici" --limit 50
./scripts/setup.sh mcp up
```

MCP endpoint: `http://localhost:8000/mcp` (open, no auth by default).

Run `./scripts/setup.sh --help` for all commands.

## Setup Script

| Command | Description |
|---------|-------------|
| `./scripts/setup.sh init` | Create `data/` dirs and env files |
| `./scripts/setup.sh local` | Create `.venv` and install deps |
| `./scripts/setup.sh local-mcp` | Run MCP over HTTP locally (port 8000) |
| `./scripts/setup.sh ingest …` | Run ingestion via Docker |
| `./scripts/setup.sh mcp up` | Start MCP container |
| `./scripts/setup.sh mcp up --tls` | MCP + Caddy HTTPS (set `MCP_DOMAIN` in `deploy/.env`) |
| `./scripts/setup.sh mcp down` | Stop MCP (+ Caddy if running) |

## Ingestion

Downloads Normattiva AKN ZIPs (cached in `data/raw/`), parses XML, and writes Markdown to `data/processed/`.

```bash
# Via setup script (Docker)
./scripts/setup.sh ingest --collection "Codici"
./scripts/setup.sh ingest --all
./scripts/setup.sh ingest --all --update          # re-download ZIPs
./scripts/setup.sh ingest --all --exclude "Regi decreti"

# Or locally
source .venv/bin/activate
python -m ingestion.pipeline --collection "Codici" --limit 50
python -m ingestion.pipeline --all
```

Pipeline flags:

| Flag | Description |
|------|-------------|
| `--collection NAME` | Single collection (API name, e.g. `"Decreti Legislativi"`) |
| `--all` | All 23 predefined collections |
| `--limit N` | Process only first N acts per collection |
| `--update` | Re-download ZIPs even if cached in `data/raw/` |
| `--no-skip-existing` | Re-process acts even if `.md` already exists |
| `--exclude NAME …` | Skip collections when using `--all` |
| `--tipo V\|O\|M` | Normattiva format type (default: auto / `V`) |

Maintenance:

```bash
python -m ingestion.reorganize          # migrate flat files to hierarchical layout
python -m ingestion.cleanup_duplicates  # fix duplicate `__N.md` filenames
```

## MCP Server

**Local IDE clients** (Cursor, Claude Desktop) — stdio:

```bash
python -m normattiva_mcp.server
```

**Remote clients** (Grok over HTTP) — Streamable HTTP:

```bash
python -m normattiva_mcp.server --transport streamable-http --host 0.0.0.0 --port 8000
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
| `search_laws(query, limit, vigente_only, collection, after_date)` | Search the Markdown corpus |
| `get_law_by_urn(urn)` | Full law content by URN |
| `get_article(urn, article_num)` | Extract a specific article |
| `list_collections()` | Ingested collections with act counts |
| `list_laws_in_collection(collection, limit, query)` | Browse a collection via `index.json` |
| `find_amendments(urn, article_num)` | Placeholder (not yet implemented) |
| `get_status()` | Filesystem layout and manifest stats |

## VPS Deployment

```bash
# On the VPS
git clone git@github.com:dcbert/normattiva-rag.git
cd normattiva-rag

./scripts/setup.sh init
# Edit deploy/.env — set MCP_DOMAIN for HTTPS, adjust DATA_PATH if needed

./scripts/setup.sh ingest --all        # populate data/processed (may take hours + disk space)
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
    Codici/
      index.json                # Fast act lookup for this collection
      acts/
        stato/decreto_legislativo/2016/2016-04-18_n50.md
  ingestion_errors.jsonl        # Parse/download failures
```

Collection folder names are slugified from API names (`"Decreti Legislativi"` → `Decreti_Legislativi`).

## Project Structure

```
ingestion/          # Download, parse, write Markdown
rag/                # Filesystem search logic
normattiva_mcp/     # MCP server (stdio or HTTP)
deploy/             # Dockerfiles + compose files
scripts/setup.sh    # Easy setup helper
docs/               # Architecture and getting-started guides
```

## Docker (manual)

If you prefer raw `docker compose` over the setup script:

```bash
cd deploy
cp .env.example .env   # or use ./scripts/setup.sh init

docker compose -f docker-compose.pipeline.yml run --rm pipeline --collection "Codici" --limit 50
docker compose -f docker-compose.mcp.yml up -d --build
docker compose -f docker-compose.mcp.yml --profile tls up -d --build
```

See [docs/GETTING_STARTED.md](docs/GETTING_STARTED.md) and [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md) for more detail.