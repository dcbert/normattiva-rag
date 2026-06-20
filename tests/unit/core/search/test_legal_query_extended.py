"""Extended legal query parsing tests."""

from __future__ import annotations

import unittest

from normattiva.core.search.legal_query import parse_legal_query


class LegalQueryExtendedTests(unittest.TestCase):
    def test_article_range_or_compound_num(self) -> None:
        hints = parse_legal_query("artt. 1117-1119 codice civile")
        self.assertTrue(hints.article_nums or hints.article_ranges)
        if hints.article_ranges:
            self.assertEqual(hints.article_ranges[0][0], "1117")
        else:
            self.assertIn("1117", hints.article_nums[0])

    def test_explicit_urn(self) -> None:
        urn = "urn:nir:stato:regio.decreto:1942-03-16;262"
        hints = parse_legal_query(urn)
        self.assertIn(urn, hints.urns)

    def test_codice_redazionale(self) -> None:
        hints = parse_legal_query("042U0262 condominio")
        self.assertIn("042U0262", hints.codici_redazionali)

    def test_content_terms_extraction(self) -> None:
        hints = parse_legal_query(
            "amministratore condominio revoca assemblea",
            query_tokens=["amministratore", "condominio", "revoca", "assemblea"],
        )
        # Legal stopwords (e.g. amministratore, condominio) are excluded from content_terms.
        self.assertIn("revoca", hints.content_terms)
        self.assertIn("assemblea", hints.content_terms)

    def test_preferred_codici_collection(self) -> None:
        hints = parse_legal_query("obblighi del condominio")
        self.assertIn("codici", hints.preferred_collections)