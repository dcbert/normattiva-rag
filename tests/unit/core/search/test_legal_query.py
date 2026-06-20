"""Tests for legal query parsing."""

from __future__ import annotations

import unittest

from normattiva.core.search.legal_query import parse_legal_query


class LegalQueryTests(unittest.TestCase):
    def test_detects_codice_civile_and_article(self) -> None:
        hints = parse_legal_query("art. 1117 codice civile condominio")
        self.assertIn("urn:nir:stato:regio.decreto:1942-03-16;262", hints.urns)
        self.assertIn("042U0262", hints.codici_redazionali)
        self.assertTrue(hints.article_nums)

    def test_detects_legge_220_2012(self) -> None:
        hints = parse_legal_query("legge 220/2012 condominio")
        self.assertIn("urn:nir:stato:legge:2012-12-11;220", hints.urns)
        self.assertIn("012G0241", hints.codici_redazionali)


if __name__ == "__main__":
    unittest.main()