"""Normattiva RAG MCP Server

Run with:
    python -m mcp.server

This exposes Italian legislation tools to Claude, Cursor, Windsurf, and other MCP clients.
"""

import os
from dotenv import load_dotenv

load_dotenv()

from .tools import get_tools_server


def main():
    mcp = get_tools_server()

    print("Starting Normattiva RAG MCP Server...")
    print("Tools available: search_laws, get_law_by_urn, get_article, find_amendments, list_collections, get_status")
    print("\nConnect this server in Claude Desktop or Cursor using stdio transport.")

    # Run with stdio transport (standard for local MCP clients)
    mcp.run(transport="stdio")


if __name__ == "__main__":
    main()
