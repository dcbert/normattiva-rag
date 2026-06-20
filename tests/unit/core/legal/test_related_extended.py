"""Extended related norms tests."""

from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from normattiva.core.legal import related as related_mod
from normattiva.core.legal.related import _find_institute_for_article, get_related_norms


class RelatedNormsExtendedTests(unittest.TestCase):
    def test_missing_institutes_file(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            missing = Path(tmp) / "legal_institutes.json"
            with mock.patch.object(related_mod, "_INSTITUTES_FILE", missing):
                result = get_related_norms(legal_institute="condominio")
            self.assertEqual(result["related"], [])

    def test_anchor_article_not_in_institute(self) -> None:
        result = get_related_norms(
            urn="urn:nir:stato:legge:2099-01-01;1",
            article_num="99",
        )
        self.assertEqual(result["related"], [])

    def test_find_institute_urn_mismatch(self) -> None:
        data = {
            "institutes": {
                "test": {
                    "anchor_acts": [{"urn": "urn:nir:other", "articles": ["1"]}],
                }
            }
        }
        with mock.patch.object(related_mod, "_load_institutes", return_value=data):
            self.assertIsNone(_find_institute_for_article("urn:nir:x", "1"))