# normattiva-rag

Self-hosted RAG + Daily Incremental Update Pipeline for Italian Legislation

> **Private repository** — Built for production-grade legal AI on official Normattiva Open Data.

## Goal

Build a high-quality, always-up-to-date **Retrieval-Augmented Generation (RAG)** system over the complete Italian normative corpus from [dati.normattiva.it](https://dati.normattiva.it/).

The system will:
- Ingest and parse **Akoma Ntoso (AKN)** XML (rich hierarchical legal structure)
- Maintain a living Postgres + pgvector database with article-level chunks and rich metadata
- Support **incremental daily updates** (new laws + amendments)
- Enable precise legal queries with citations, temporal filtering ("as of date X"), and "vigente" status
- Be fully self-hosted (Docker, your existing stack)

This project extends the excellent open work from [italia-corpus](https://github.com/ahmeabd/italia-corpus) and [italia-corpus-script](https://github.com/ahmeabd/italia-corpus-script).

## Why This Matters

- Normattiva data is now **CC-BY 4.0** (full open since Jan 2026)
- >280,000 acts, hundreds of thousands of articles
- Legal RAG requires structure preservation, temporal awareness, and strong citation discipline
- Existing community pipeline already solves daily sync from the official API

## Key Features (Target)

- **Ingestion Pipeline**: Daily job pulling from Normattiva OpenData API (AKN preferred)
- **Structured Storage**: Postgres tables for acts, articles/provisions, amendments (graph-friendly)
- **Smart Chunking**: Hierarchical (act → section → article) + rich metadata for filtering
- **Hybrid Search**: Semantic (pgvector) + full-text + metadata filters (vigente, date range, act type, URN)
- **Temporal Queries**: Point-in-time retrieval and amendment history
- **Strong Citations**: Every answer links back to official URN/ELI on normattiva.it
- **Self-hosted & Private**: Docker Compose, integrates with your RaccBuddy / Umbrel setup
- **Agent-Ready**: Exposable as a tool for LangGraph agents

## Current Status (June 17, 2026)

- [x] Private repo created
- [x] High-level plan + architecture documented
- [x] **Basic ingestion pipeline skeleton added** (runnable today)
  - `ingestion/normattiva_client.py` — Download collections from official API
  - `ingestion/akn_parser.py` — Parse Akoma Ntoso XML → metadata + body text
  - `ingestion/chunker.py` — Basic article-aware chunking
  - `ingestion/pipeline.py` — Full orchestrator (download → parse → Markdown export)
- [x] Docker Compose with pgvector/Postgres ready
- [x] requirements.txt + .env.example

**Next immediate goals**:
- Test the pipeline on a real small collection
- Improve AKN parsing (better metadata + article extraction)
- Move from Markdown export to direct Postgres + pgvector upsert
- Add proper delta / incremental logic

## Tech Stack

- **Language**: Python 3.12+
- **Database**: PostgreSQL + pgvector
- **Orchestration**: Docker Compose + cron / Prefect (light)
- **RAG Framework**: LlamaIndex (metadata-first) or LangGraph
- **Embeddings**: Local multilingual (BGE-M3 or fine-tuned) or API
- **LLM**: Local strong model (Qwen2.5 / your existing setup) or Claude-class

## Project Structure

```
normattiva-rag/
├── README.md
├── LICENSE
├── .gitignore
├── docker-compose.yml
├── requirements.txt
├── .env.example
├── ingestion/
│   ├── __init__.py
│   ├── normattiva_client.py     # API client
│   ├── akn_parser.py            # Akoma Ntoso parser
│   ├── chunker.py               # Chunking logic
│   └── pipeline.py              # Main orchestrator
├── rag/                     # (future) RAG layer
├── db/                      # (future) Schema + migrations
├── docs/
└── data/                    # Generated (raw + processed)
```

## How to Run the Ingestion Pipeline (Today)

```bash
# 1. Clone
git clone git@github.com:dcbert/normattiva-rag.git
cd normattiva-rag

# 2. Setup environment
cp .env.example .env
# (Optional) Edit paths if needed

# 3. (Recommended) Start Postgres/pgvector
docker compose up -d db

# 4. Install Python dependencies
python -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt

# 5. Run pipeline on a collection (example: first few acts of "Codici")
python -m ingestion.pipeline --collection "Codici" --tipo V --limit 5

# Output will go to ./data/processed/Codici/
```

**Note**: The first run will download a full collection ZIP (can be large). Use `--limit` for quick testing.

## Next Development Steps (Prioritized)

1. **Test & improve parsing** on real data (better title/URN extraction, proper article splitting).
2. **Add Postgres upsert** (acts + articles tables) instead of just Markdown files.
3. **Implement incremental/delta logic** (only process changed acts).
4. **Rich chunking + embedding** into pgvector.
5. **Build simple RAG retriever** with metadata filters.
6. **Daily scheduler** + monitoring.

## License & Attribution

- Code: MIT
- Data: CC-BY 4.0 — must attribute "Fonte: dati.normattiva.it / Normattiva"
- Built on top of community work in italia-corpus

**Status**: Active development — basic pipeline skeleton is live and runnable.
