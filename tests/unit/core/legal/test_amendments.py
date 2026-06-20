"""Tests for amendment extraction."""

from __future__ import annotations

import unittest

from normattiva.core.legal.amendments import extract_amendments_from_act


SAMPLE_LAW = """
Art. 3

1. All'articolo 1117 del codice civile sono apportate le seguenti modificazioni.
2. L'articolo 1129 del codice civile è sostituito dal seguente.
"""


class AmendmentExtractionTests(unittest.TestCase):
    def test_extracts_codice_civile_amendments(self) -> None:
        records = extract_amendments_from_act(
            SAMPLE_LAW,
            amending_urn="urn:nir:stato:legge:2012-12-11;220",
            amending_titolo="Legge 220/2012",
            effect_date="2012-12-11",
        )
        articles = {r.target_article for r in records}
        self.assertIn("1117", articles)
        self.assertIn("1129", articles)
        self.assertTrue(all(r.target_urn.endswith(";262") for r in records))

    def test_article_range_and_replace_action(self) -> None:
        text = "L'articolo 10 del codice civile è sostituito dal seguente."
        records = extract_amendments_from_act(
            text,
            amending_urn="urn:nir:stato:legge:2000-01-01;1",
        )
        self.assertEqual(records[0].target_article, "10")
        self.assertIn(records[0].action, {"modify", "replace"})

    def test_deduplicates_same_target(self) -> None:
        text = (
            "All'articolo 5 del codice civile ... "
            "All'articolo 5 del codice civile ..."
        )
        records = extract_amendments_from_act(text, amending_urn="urn:x")
        self.assertEqual(len(records), 1)


if __name__ == "__main__":
    unittest.main()