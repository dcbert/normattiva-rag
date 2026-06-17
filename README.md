# normattiva-rag

Self-hosted RAG + Daily Incremental Update Pipeline for Italian Legislation

## Current Approach: Filesystem-based

The project saves all processed acts as **Markdown + YAML frontmatter** files on disk.
The MCP server searches directly over these files.

This is simple, transparent, and works well without a database initially.

## How to Use

### 1. Ingest Data (Save MD files)

```bash
git clone git@github.com:dcbert/normattiva-rag.git
cd normattiva-rag

pip install -r requirements.txt

# Ingest a collection (saves .md files to data/processed/)
python -m ingestion.pipeline --collection "Codici" --limit 50
```

### 2. Run the MCP Server

```bash
python -m mcp.server
```

You can now use the tools from Claude, Cursor, etc.

### Available MCP Tools

- `search_laws(query, ...)` — Searches the local Markdown files
- `get_law_by_urn(urn)` — Returns full content of a law
- `get_article(urn, article_num)` — Extracts a specific article
- `list_collections()`
- `get_status()`

## Project Structure

```
data/processed/          # All .md files are saved here
├── Codici/
├── Decreti_Legislativi/
└── ...

mcp/
rag/filesystem_search.py   # Real search logic over .md files
```

## Advantages of Filesystem Approach

- Simple and auditable
- Easy to inspect individual laws
- No database needed initially
- Can later add pgvector on top without changing much
