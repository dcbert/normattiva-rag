"""Unit tests for search engine helper functions."""

from __future__ import annotations

import unittest

from normattiva.core.search.engine import (
    ActRecord,
    SearchEngine,
    _is_urn_query,
    _normalize_bool,
    _query_tokens,
    _score_metadata_match,
    get_last_search_stats,
    load_manifest,
)


class EngineHelperTests(unittest.TestCase):
    def test_normalize_bool(self) -> None:
        self.assertTrue(_normalize_bool("true"))
        self.assertFalse(_normalize_bool("false"))
        self.assertTrue(_normalize_bool(None))

    def test_is_urn_query(self) -> None:
        self.assertTrue(_is_urn_query("urn:nir:stato:legge:2012-12-11;220"))
        self.assertFalse(_is_urn_query("codice civile"))

    def test_query_tokens_filters_stopwords(self) -> None:
        tokens = _query_tokens("il codice del condominio")
        self.assertNotIn("il", tokens)
        self.assertIn("codice", tokens)

    def test_score_metadata_urn_exact(self) -> None:
        record = ActRecord(
            urn="urn:nir:stato:legge:2012-12-11;220",
            titolo="Legge 220",
            tipo="LEGGE",
            emettitore="stato",
            numero="220",
            data_emanazione="2012-12-11",
            year="2012",
            codice_redazionale="012G0241",
            collection_slug="dl",
            collection_name="DL",
            file_path="/tmp/x.md",
            vigente=True,
        )
        score = _score_metadata_match("urn:nir:stato:legge:2012-12-11;220", record)
        self.assertGreaterEqual(score, 0.8)

    def test_empty_search_returns_empty(self) -> None:
        engine = SearchEngine.__new__(SearchEngine)
        engine.catalog = type("C", (), {"ensure_loaded": lambda self: None})()
        engine.fts = type("F", (), {"exists": lambda self: False})()
        # Use real SearchEngine with nonexistent dir for empty query only
        from pathlib import Path
        import tempfile

        with tempfile.TemporaryDirectory() as tmp:
            real = SearchEngine(Path(tmp))
            self.assertEqual(real.search(""), [])
            self.assertEqual(real.search("   "), [])

    def test_load_manifest_missing(self) -> None:
        from pathlib import Path
        import tempfile

        with tempfile.TemporaryDirectory() as tmp:
            self.assertEqual(load_manifest(Path(tmp)), {})

    def test_get_last_search_stats_initially_empty(self) -> None:
        stats = get_last_search_stats()
        self.assertIsInstance(stats, dict)