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

## Tech Stack

- **Language**: Python 3.12+
- **Database**: PostgreSQL + pgvector (your preferred stack)
- **Orchestration**: Docker Compose + cron / Prefect (light)
- **RAG Framework**: LlamaIndex (metadata-first) or LangGraph
- **Embeddings**: Local multilingual (BGE-M3 or fine-tuned) or API
- **LLM**: Local strong model (Qwen2.5 / your existing setup) or Claude-class
- **Storage (raw)**: Local / MinIO for versioned AKN ZIPs

## Project Structure (Planned)

```
normattiva-rag/
├── README.md
├── LICENSE
├── .gitignore
├── docker-compose.yml
├── requirements.txt
├── pyproject.toml
├── ingestion/                 # Pipeline extending italia-corpus-script
│   ├── pipeline.py
│   ├── akn_parser.py
│   ├── normattiva_client.py
│   ├── db_models.py
│   └── chunker.py
├── rag/                     # RAG application layer
│   ├── retriever.py
│   ├── query_router.py
│   ├── prompt_templates.py
│   └── evaluation/
├── db/                      # Schema, migrations, seeds
│   ├── schema.sql
│   └── alembic/
├── docker/
├── docs/
│   ├── architecture.md
│   ├── chunking_strategy.md
│   └── api_reference.md
└── tests/
```

## Current Status (June 2026)

- [x] Private repo created on GitHub (dcbert/normattiva-rag)
- [x] High-level architecture & plan documented
- [ ] Fork/extend italia-corpus ingestion pipeline
- [ ] Define Postgres schema (acts, articles, amendments, chunks)
- [ ] Implement smart chunker with rich metadata
- [ ] Basic hybrid retriever + simple UI prototype
- [ ] Daily sync job (Dockerized)
- [ ] Integration hooks for RaccBuddy / LangGraph

## Next Steps (Prioritized)

1. **Week 1**: Deep-dive into Normattiva API + italia-corpus-script. Reproduce local ingestion of one collection (e.g. recent DL or Codice Civile).
2. **Week 1-2**: Design & implement core DB schema + article-level chunking with metadata.
3. **Week 2-3**: Build ingestion pipeline that upserts to Postgres + pgvector (incremental).
4. **Week 3+**: RAG layer (LlamaIndex custom retriever with filters) + evaluation harness.
5. **Ongoing**: Temporal queries, amendment graph, agent tool exposure, monitoring.

## How to Run (Once Implemented)

```bash
# 1. Clone
git clone git@github.com:dcbert/normattiva-rag.git
cd normattiva-rag

# 2. Setup env
cp .env.example .env
# Edit: DATABASE_URL, NORMATTIVA_API_*, etc.

# 3. Start stack
docker compose up -d

# 4. Run ingestion for first time (or daily via cron)
python -m ingestion.pipeline --collection "Codici" --full

# 5. Query via simple UI or API
```

## License & Attribution

- Code: MIT (or your preferred)
- Data: CC-BY 4.0 — **must attribute** "Fonte: dati.normattiva.it / Normattiva - dati.normattiva.it"
- Built on top of [italia-corpus](https://github.com/ahmeabd/italia-corpus) (public domain data + MIT script)

## Contributing

This is currently a personal/production project. Issues and PRs welcome once it stabilizes.

## Contact / Context

Part of broader self-hosted AI infrastructure (RaccBuddy, MinerSentinel, etc.).

**Status**: Active development started June 2026.
