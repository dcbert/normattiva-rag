# Getting Started (Development)

## Prerequisites

- Docker + Docker Compose
- Python 3.12+
- PostgreSQL with pgvector extension (or use the docker service)
- Git
- (Optional) Access to Normattiva OpenData API (public, no key needed for basic use)

## Quick Local Setup

```bash
git clone git@github.com:dcbert/normattiva-rag.git
cd normattiva-rag

# Create env file
cp .env.example .env
# Edit DATABASE_URL and any API settings

# Start Postgres + pgvector
docker compose up -d db

# Install Python deps (local dev)
python -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt

# Run a test ingestion on a small collection
python -m ingestion.pipeline --help
```

## Next Development Tasks

See the prioritized list in the main README.

## Useful Commands (Once Built)

- Full sync of one collection
- Rebuild vector index
- Query test via Python REPL or simple Streamlit UI
