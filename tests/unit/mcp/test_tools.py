"""Integration tests for all 14 MCP tools via FastMCP call_tool."""

from __future__ import annotations

import asyncio
import json
from typing import Any, Dict

import pytest

from normattiva.mcp.tools import get_tools_server
from tests.conftest import AMENDING_URN, CC_URN


async def _call(mcp, tool: str, args: Dict[str, Any]) -> Dict[str, Any]:
    content, _meta = await mcp.call_tool(tool, args)
    return json.loads(content[0].text)


def _run(coro):
    return asyncio.run(coro)


@pytest.fixture
def mcp_server(patch_processed_dir):
    return get_tools_server()


def test_search_laws(mcp_server, patch_processed_dir) -> None:
    out = _run(_call(mcp_server, "search_laws", {"query": "Test Codice", "limit": 5}))
    assert out["ok"] is True
    assert len(out["data"]) >= 1
    assert out["data"][0]["urn"] == CC_URN


def test_search_articles(mcp_server, patch_processed_dir) -> None:
    out = _run(_call(mcp_server, "search_articles", {"query": "condomino", "limit": 5}))
    assert out["ok"] is True
    assert len(out["data"]) >= 1


def test_list_articles(mcp_server, patch_processed_dir) -> None:
    out = _run(_call(mcp_server, "list_articles", {"urn": CC_URN}))
    assert out["ok"] is True
    nums = {a["article_num"] for a in out["data"]}
    assert any("1117" in n for n in nums)


def test_get_articles(mcp_server, patch_processed_dir) -> None:
    out = _run(_call(mcp_server, "get_articles", {"urn": CC_URN, "article_nums": ["1117", "1118"]}))
    assert out["ok"] is True
    assert len(out["data"]) == 2


def test_get_consolidated_article(mcp_server, patch_processed_dir) -> None:
    out = _run(_call(mcp_server, "get_consolidated_article", {"urn": CC_URN, "article_num": "1117"}))
    assert out["ok"] is True
    assert "condomino" in out["data"]["text"].lower()


def test_get_law_by_urn(mcp_server, patch_processed_dir) -> None:
    out = _run(_call(mcp_server, "get_law_by_urn", {"urn": CC_URN}))
    assert out["ok"] is True
    assert "condomino" in str(out["data"]).lower()


def test_get_article(mcp_server, patch_processed_dir) -> None:
    out = _run(_call(mcp_server, "get_article", {"urn": CC_URN, "article_num": "1117"}))
    assert out["ok"] is True
    assert "1117" in str(out["data"]["article_num"])


def test_get_act_metadata(mcp_server, patch_processed_dir) -> None:
    out = _run(_call(mcp_server, "get_act_metadata", {"urn": CC_URN}))
    assert out["ok"] is True
    assert out["data"]["urn"] == CC_URN
    assert "body" not in out["data"]


def test_resolve_legal_reference(mcp_server, patch_processed_dir) -> None:
    out = _run(_call(mcp_server, "resolve_legal_reference", {"query": "art. 1117 codice civile"}))
    assert out["ok"] is True
    assert out["data"]["resolved"]["urn"] == CC_URN


def test_get_related_norms(mcp_server, patch_processed_dir) -> None:
    out = _run(_call(
        mcp_server,
        "get_related_norms",
        {"urn": CC_URN, "article_num": "1117", "max_related": 5},
    ))
    assert out["ok"] is True
    assert out["data"]["anchor"]["institute"] == "condominio"


def test_find_amendments(mcp_server, patch_processed_dir) -> None:
    out = _run(_call(mcp_server, "find_amendments", {"urn": AMENDING_URN}))
    assert out["ok"] is True
    targets = {r["target_article"] for r in out["data"]}
    assert "1117" in targets

    filtered = _run(_call(
        mcp_server,
        "find_amendments",
        {"urn": AMENDING_URN, "article_num": "1117"},
    ))
    assert all(r["target_article"] == "1117" for r in filtered["data"])


def test_list_collections(mcp_server, patch_processed_dir) -> None:
    out = _run(_call(mcp_server, "list_collections", {}))
    assert out["ok"] is True
    assert len(out["data"]) >= 1


def test_list_laws_in_collection(mcp_server, patch_processed_dir) -> None:
    out = _run(_call(
        mcp_server,
        "list_laws_in_collection",
        {"collection": "Test Codici", "limit": 10, "query": "220"},
    ))
    assert out["ok"] is True
    assert any("220" in (a.get("titolo") or "") for a in out["data"])

    missing = _run(_call(mcp_server, "list_laws_in_collection", {"collection": "Missing"}))
    assert missing["ok"] is False


def test_get_status(mcp_server, patch_processed_dir) -> None:
    out = _run(_call(mcp_server, "get_status", {}))
    assert out["ok"] is True
    assert out["data"]["collections_ingested"] >= 1
    assert out["data"]["search_index_ready"] is True


def test_tool_error_paths(mcp_server, patch_processed_dir) -> None:
    missing = _run(_call(mcp_server, "get_article", {"urn": CC_URN, "article_num": "99999"}))
    assert missing["ok"] is False

    not_found = _run(_call(mcp_server, "get_law_by_urn", {"urn": "urn:nir:stato:legge:2099-01-01;999"}))
    assert not_found["ok"] is False

    amend_missing = _run(_call(mcp_server, "find_amendments", {"urn": "urn:nir:missing"}))
    assert amend_missing["ok"] is False


def test_get_tools_server_with_auth() -> None:
    mcp = get_tools_server(api_token="secret", host="0.0.0.0", port=9000, public_url="https://example.com")
    assert mcp is not None