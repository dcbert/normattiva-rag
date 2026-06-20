"""Tests for MCP observability helpers."""

from __future__ import annotations

import unittest

from normattiva.mcp.observability import summarize_args, summarize_result


class ObservabilityTests(unittest.TestCase):
    def test_summarize_args_truncates_long_fields(self) -> None:
        out = summarize_args(
            "get_article",
            {"urn": "urn:nir:stato:legge:2012-12-11;220", "text": "x" * 500, "limit": 10},
        )
        self.assertIn("chars", out["text"])
        self.assertEqual(str(out["limit"]), "10")

    def test_summarize_search_hits(self) -> None:
        out = summarize_result(
            "search_laws",
            [{"titolo": "Codice civile", "score": 0.95}],
        )
        self.assertEqual(out["hits"], 1)
        self.assertEqual(out["top_score"], 0.95)

    def test_summarize_get_article(self) -> None:
        out = summarize_result(
            "get_article",
            {"urn": "x", "titolo": "Test", "text": "body"},
        )
        self.assertEqual(out["text_chars"], 4)

    def test_summarize_error_dict(self) -> None:
        out = summarize_result("get_law_by_urn", {"error": "not found"})
        self.assertEqual(out["error"], "not found")

    def test_summarize_get_status(self) -> None:
        out = summarize_result(
            "get_status",
            {"collections_ingested": 5, "search_index_ready": True},
        )
        self.assertEqual(out["collections"], 5)