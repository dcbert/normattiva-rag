"""Normattiva RAG MCP Server

Local (stdio):
    python -m normattiva_mcp.server

Remote HTTP for Grok / other MCP clients:
    python -m normattiva_mcp.server --transport streamable-http --host 0.0.0.0 --port 8000
"""

import argparse
import os
import sys

from dotenv import load_dotenv

load_dotenv()

from .observability import log_startup, setup_logging
from .tools import get_tools_server


def _env_int(name: str, default: int) -> int:
    value = os.getenv(name)
    if value is None:
        return default
    return int(value)


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Normattiva RAG MCP Server")
    parser.add_argument(
        "--transport",
        choices=["stdio", "sse", "streamable-http"],
        default=os.getenv("MCP_TRANSPORT", "stdio"),
        help="Transport protocol (default: stdio, use streamable-http for remote Grok access)",
    )
    parser.add_argument(
        "--host",
        default=os.getenv("MCP_HOST", "127.0.0.1"),
        help="Bind host for HTTP transports (default: 127.0.0.1, use 0.0.0.0 on VPS)",
    )
    parser.add_argument(
        "--port",
        type=int,
        default=_env_int("MCP_PORT", 8000),
        help="Bind port for HTTP transports (default: 8000)",
    )
    parser.add_argument(
        "--public-url",
        default=os.getenv("MCP_PUBLIC_URL"),
        help="Public HTTPS URL (e.g. https://mcp.example.com) for auth metadata",
    )
    return parser


def main(argv: list[str] | None = None) -> None:
    args = build_parser().parse_args(argv)
    api_token = os.getenv("MCP_API_TOKEN") or None
    processed_dir = os.getenv("PROCESSED_DIR", "./data/processed")

    setup_logging()
    log_startup(processed_dir)

    mcp = get_tools_server(
        host=args.host,
        port=args.port,
        api_token=api_token,
        public_url=args.public_url,
    )

    if args.transport == "stdio":
        print("Starting Normattiva RAG MCP Server (stdio)...", file=sys.stderr)
        print(
            "Tools: search_laws, get_law_by_urn, get_article, "
            "list_collections, list_laws_in_collection, find_amendments, get_status",
            file=sys.stderr,
        )
    else:
        base = (args.public_url or f"http://{args.host}:{args.port}").rstrip("/")
        print(f"Starting Normattiva RAG MCP Server ({args.transport})...", file=sys.stderr)
        print(f"Endpoint: {base}/mcp", file=sys.stderr)
        if api_token:
            print("Auth: Bearer token required (MCP_API_TOKEN)", file=sys.stderr)
        else:
            print("Auth: none (open endpoint)", file=sys.stderr)
        grok_cmd = f"grok mcp add --transport http normattiva {base}/mcp"
        if api_token:
            grok_cmd += ' --header "Authorization: Bearer <MCP_API_TOKEN>"'
        print(f"Grok config example:\n  {grok_cmd}", file=sys.stderr)

    mcp.run(transport=args.transport)


if __name__ == "__main__":
    main()