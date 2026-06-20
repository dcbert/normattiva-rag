"""Tests for related norms discovery."""

from __future__ import annotations

import unittest

from normattiva.core.legal.related import get_related_norms


class RelatedNormsTests(unittest.TestCase):
    def test_condominio_institute(self) -> None:
        result = get_related_norms(legal_institute="condominio", max_related=5)
        self.assertEqual(result["anchor"]["institute"], "condominio")
        self.assertGreater(len(result["related"]), 0)
        urns = {r.get("urn") for r in result["related"]}
        self.assertIn("urn:nir:stato:legge:2012-12-11;220", urns)

    def test_anchor_article(self) -> None:
        result = get_related_norms(
            urn="urn:nir:stato:regio.decreto:1942-03-16;262",
            article_num="1117",
            max_related=10,
        )
        self.assertEqual(result["anchor"]["institute"], "condominio")

    def test_unknown_institute_returns_empty(self) -> None:
        result = get_related_norms(legal_institute="nonexistent_institute")
        self.assertEqual(result["related"], [])


if __name__ == "__main__":
    unittest.main()