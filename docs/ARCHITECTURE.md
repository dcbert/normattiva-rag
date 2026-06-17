# Architecture Overview

## High-Level Components

1. **Ingestion & Sync Layer** (`ingestion/`)
   - Normattiva OpenData API client
   - AKN XML parser (Akoma Ntoso 3.0)
   - Delta detection & incremental processing
   - Upsert to Postgres (acts + articles + amendments)
   - Chunk generation + embedding (only changed content)

2. **Data Layer** (`db/`)
   - PostgreSQL + pgvector
   - Core tables:
     - acts (urn PK, metadata, vigente, dates)
     - articles (act_urn FK, article_num, text, hierarchy_path, effective/repeal dates)
     - amendments (source → target graph)
     - chunks (for vector search with rich metadata)
     - sync_log
   - Optional: JSONB for flexible AKN metadata

3. **RAG Application Layer** (`rag/`)
   - Hybrid retriever (semantic + keyword + metadata filters)
   - Query router / classifier (current law? historical? specific article?)
   - Context assembler (include hierarchy + amendment history)
   - Prompt templates with strict citation rules
   - LLM generation with source grounding

4. **Orchestration & Ops**
   - Docker Compose (Postgres, ingestion worker, optional UI)
   - Daily cron / Prefect flow
   - Monitoring (freshness, errors, index stats)
   - Versioned raw storage (MinIO or local)

## Data Flow (Daily Update)

1. Trigger (cron or event)
2. Query Normattiva for changed collections since last_sync
3. Download AKN ZIPs
4. Parse → extract acts/articles/amendments
5. Upsert to relational tables
6. Generate/update chunks + embeddings (delta only)
7. Update vector index
8. Log sync results + freshness metrics

## Chunking Philosophy

Legal text requires **structure preservation**:

- Never split mid-article
- Always attach parent hierarchy context
- Rich metadata on every chunk for precise filtering
- Support for temporal versions

See `docs/chunking_strategy.md` (to be written).

## Integration Points

- Exposable as MCP tool or LangGraph tool for RaccBuddy
- REST API for other services
- Future: Link to case law / other open legal datasets
