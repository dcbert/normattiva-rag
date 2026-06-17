# normattiva-rag

Self-hosted RAG + Daily Incremental Update Pipeline for Italian Legislation

> **Private repository** — Built for production-grade legal AI on official Normattiva Open Data.

## Goal

Build a high-quality, always-up-to-date **Retrieval-Augmented Generation (RAG)** system over the complete Italian normative corpus from [dati.normattiva.it](https://dati.normattiva.it/).

## Current Status (June 17, 2026)

- [x] Private repo created
- [x] Ingestion pipeline skeleton (download + AKN parsing)
- [x] Improved Akoma Ntoso parser with article extraction
- [x] **Full MCP Server implemented** (`mcp/`)
- [ ] Real RAG retriever + Postgres + pgvector
- [ ] Connection of MCP tools to actual search

## MCP Server (Ready to Use)

We have a complete **MCP server** that exposes powerful tools for Italian law.

### Available Tools

| Tool | Description |
|------|-------------|
| `search_laws` | Natural language search over legislation |
| `get_law_by_urn` | Get full consolidated text by URN |
| `get_article` | Retrieve specific article with context |
| `find_amendments` | Find what modified a law/article |
| `list_collections` | List available collections |
| `get_status` | System health and data stats |

### How to Run the MCP Server

```bash
# 1. Install dependencies
pip install -r requirements.txt

# 2. Run the server (stdio mode for Claude/Cursor)
python -m mcp.server
```

You can now connect this server in:
- **Claude Desktop** (Settings → Developer → MCP Servers)
- **Cursor** / Windsurf / other MCP-compatible editors

> **Note**: Currently returns high-quality mock data. Real retrieval will be connected once the vector DB layer is ready.

## Project Structure

```
normattiva-rag/
├── mcp/
│   ├── __init__.py
│   ├── server.py          # Entry point
│   └── tools.py           # All tool definitions
├── ingestion/
├── rag/                 # (coming soon) Real retriever
├── db/
└── ...
```

## Next Priorities

1. Build real retriever + Postgres/pgvector storage
2. Connect MCP tools to the real retriever
3. Improve parsing quality with real data
4. Add daily sync scheduler
