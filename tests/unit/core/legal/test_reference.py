"""Tests for legal reference resolution."""

from __future__ import annotations

import unittest

from normattiva.core.legal.reference import resolve_legal_reference


class LegalReferenceTests(unittest.TestCase):
    def test_resolve_codice_civile_article(self) -> None:
        result = resolve_legal_reference("art. 1117 codice civile")
        self.assertIsNotNone(result["resolved"])
        self.assertEqual(
            result["resolved"]["urn"],
            "urn:nir:stato:regio.decreto:1942-03-16;262",
        )
        self.assertEqual(result["resolved"]["article_num"], "1117")
        self.assertGreaterEqual(result["confidence"], 0.85)

    def test_resolve_legge_220(self) -> None:
        result = resolve_legal_reference("legge 220/2012")
        self.assertEqual(
            result["resolved"]["urn"],
            "urn:nir:stato:legge:2012-12-11;220",
        )

    def test_resolve_law_ref_with_article(self) -> None:
        result = resolve_legal_reference("art. 3 legge 220/2012")
        self.assertEqual(result["resolved"]["article_num"], "3")
        self.assertGreaterEqual(result["confidence"], 0.85)

    def test_unresolved_query(self) -> None:
        result = resolve_legal_reference("normativa generica")
        self.assertIsNone(result["resolved"])
        self.assertEqual(result["confidence"], 0.0)

    def test_unknown_law_ref_no_match(self) -> None:
        result = resolve_legal_reference("legge 999/2099 art. 1")
        self.assertIsNone(result["resolved"])


if __name__ == "__main__":
    unittest.main()