"""Tests for search relevance helpers."""

from __future__ import annotations

import unittest

from normattiva.core.search.engine import ActRecord, _apply_collection_boost, _fts_query, _query_tokens
from normattiva.core.search.legal_query import parse_legal_query


class SearchIndexHelperTests(unittest.TestCase):
    def test_relaxed_fts_query_for_long_search(self) -> None:
        tokens = _query_tokens("amministratore di condominio obblighi revoca")
        self.assertGreaterEqual(len(tokens), 4)
        expr = _fts_query("amministratore di condominio obblighi revoca", relaxed=True)
        self.assertIsNotNone(expr)
        self.assertIn(" OR ", expr or "")

    def test_codici_collection_boost(self) -> None:
        record = ActRecord(
            urn="urn:nir:stato:regio.decreto:1942-03-16;262",
            titolo="Approvazione del testo del Codice civile.",
            tipo="REGIO DECRETO",
            emettitore="stato",
            numero="262",
            data_emanazione="1942-03-16",
            year="1942",
            codice_redazionale="042U0262",
            collection_slug="Codici",
            collection_name="Codici",
            file_path="/tmp/x.md",
            vigente=True,
        )
        self.assertGreater(_apply_collection_boost(record, True), 0.5)

    def test_legal_hints_trigger_reference(self) -> None:
        hints = parse_legal_query("Codice Civile")
        self.assertTrue(hints.has_legal_reference)


if __name__ == "__main__":
    unittest.main()