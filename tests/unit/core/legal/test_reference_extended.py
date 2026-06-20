"""Extended legal reference resolution tests."""

from __future__ import annotations

import unittest
from unittest import mock

from normattiva.core.legal import reference as ref_mod
from normattiva.core.legal.reference import resolve_legal_reference
from normattiva.core.search.legal_query import LegalQueryHints


class LegalReferenceExtendedTests(unittest.TestCase):
    def test_law_refs_branch_without_urns(self) -> None:
        hints = LegalQueryHints(
            raw_query="legge 220/2012",
            law_refs=[("220", "2012")],
            article_nums=["3"],
        )
        with mock.patch.object(ref_mod, "parse_legal_query", return_value=hints):
            result = resolve_legal_reference("legge 220/2012 art. 3")
        self.assertIsNotNone(result["resolved"])
        self.assertEqual(result["resolved"]["urn"], "urn:nir:stato:legge:2012-12-11;220")
        self.assertEqual(result["resolved"]["article_num"], "3")
        self.assertGreaterEqual(result["confidence"], 0.85)

    def test_urn_without_known_meta_uses_codice_hint(self) -> None:
        hints = LegalQueryHints(
            raw_query="042U0262",
            urns=["urn:nir:stato:regio.decreto:1942-03-16;262"],
            codici_redazionali=["042U0262"],
        )
        with mock.patch.object(ref_mod, "parse_legal_query", return_value=hints):
            result = resolve_legal_reference("042U0262")
        self.assertEqual(result["resolved"]["codice_redazionale"], "042U0262")

    def test_explicit_urn_high_confidence(self) -> None:
        result = resolve_legal_reference(f"urn:nir:stato:regio.decreto:1942-03-16;262 art. 1117")
        self.assertEqual(result["confidence"], 0.95)