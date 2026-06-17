# Getting Started

## Prerequisites

- Docker + Docker Compose (for containerized ingest/MCP)
- Python 3.12+ (for local development)
- Git
- Sufficient disk space for full ingest (~200k acts, tens of GB)

## Quick Setup (recommended)

```bash
git clone git@github.com:dcbert/normattiva-rag.git
cd normattiva-rag

./scripts/setup.sh init
./scripts/setup.sh ingest --collection "Codici" --limit 50
./scripts/setup.sh mcp up
```

Check the MCP health endpoint: `curl http://localhost:8000/health`

## Setup Script Reference

```bash
./scripts/setup.sh init                              # dirs + .env files
./scripts/setup.sh local                             # .venv + pip install
./scripts/setup.sh local-mcp                         # MCP on :8000 (no Docker)

./scripts/setup.sh ingest --collection "Codici"      # single collection
./scripts/setup.sh ingest --all                      # all 23 collections
./scripts/setup.sh ingest --all --update             # re-download ZIPs
./scripts/setup.sh ingest --all --exclude "Regi decreti"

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

python -m ingestion.pipeline --collection "Codici" --limit 50
python -m normattiva_mcp.server                      # stdio for IDE clients
python -m normattiva_mcp.server --transport streamable-http --host 0.0.0.0 --port 8000
```

## Environment Variables

Root `.env` (local Python):

| Variable | Default | Description |
|----------|---------|-------------|
| `RAW_DATA_DIR` | `./data/raw` | Cached Normattiva ZIPs |
| `PROCESSED_DIR` | `./data/processed` | Markdown output |
| `DATA_DIR` | `./data` | Parent dir (errors log) |
| `NORMATTIVA_API_BASE` | Normattiva API URL | API endpoint |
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

`./scripts/setup.sh init` creates both env files with sensible defaults pointing at `./data`.

## Ingestion

Collection names match the Normattiva API (with spaces), e.g. `"Codici"`, `"Decreti Legislativi"`, `"Regi decreti"`.

```bash
python -m ingestion.pipeline --collection "Codici"
python -m ingestion.pipeline --all
python -m ingestion.pipeline --all --update
python -m ingestion.pipeline --all --no-skip-existing
python -m ingestion.pipeline --all --exclude "Regi decreti" --limit 100
```

By default:
- ZIPs are reused from `data/raw/` (use `--update` to re-download)
- Existing `.md` files are skipped (use `--no-skip-existing` to re-process)

Errors are logged to `data/ingestion_errors.jsonl`.

## Maintenance

```bash
python -m ingestion.reorganize          # migrate flat acts/ to hierarchical layout
python -m ingestion.cleanup_duplicates  # rename orphaned __N.md files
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

## Docker (manual)

```bash
cd deploy
# deploy/.env is created by ./scripts/setup.sh init

docker compose -f docker-compose.pipeline.yml run --rm pipeline --collection "Codici" --limit 50
docker compose -f docker-compose.mcp.yml up -d --build
docker compose -f docker-compose.mcp.yml --profile tls up -d --build
```