"""Tests for collection merge helpers."""

from __future__ import annotations

import unittest

from normattiva.ingestion.collections import (
    DEFAULT_INGEST_EXCLUDED,
    merge_collections_by_name,
    pick_formato_richiesta,
    resolve_ingest_exclusions,
)


class CollectionsTests(unittest.TestCase):
    def test_pick_formato_prefers_vigente(self) -> None:
        self.assertEqual(pick_formato_richiesta({"V", "O"}), "V")
        self.assertEqual(pick_formato_richiesta({"O"}), "O")
        self.assertEqual(pick_formato_richiesta({"M"}), "M")
        self.assertEqual(pick_formato_richiesta(set()), "V")

    def test_merge_collections_by_name(self) -> None:
        rows = [
            {"nomeCollezione": "Codici", "formatoCollezione": "O", "numeroAtti": 1},
            {"nomeCollezione": "Codici", "formatoCollezione": "V", "numeroAtti": 2},
            {"nomeCollezione": "DPR", "formatoCollezione": "V", "numeroAtti": 10},
        ]
        merged = merge_collections_by_name(rows)
        self.assertEqual(len(merged), 2)
        codici = next(m for m in merged if m["nomeCollezione"] == "Codici")
        self.assertEqual(codici["formatoCollezione"], "V")
        self.assertEqual(codici["numeroAtti"], 2)

    def test_default_ingest_exclusions_cover_historical_corpora(self) -> None:
        self.assertIn("Regi decreti", DEFAULT_INGEST_EXCLUDED)
        self.assertIn("Atti normativi abrogati (in originale)", DEFAULT_INGEST_EXCLUDED)
        self.assertIn("DL decaduti", DEFAULT_INGEST_EXCLUDED)

    def test_resolve_ingest_exclusions_include_override(self) -> None:
        excluded = resolve_ingest_exclusions(include=["Regi decreti"])
        self.assertNotIn("regi decreti", excluded)
        self.assertIn("dl decaduti", excluded)

    def test_resolve_ingest_exclusions_extra_exclude(self) -> None:
        excluded = resolve_ingest_exclusions(exclude=["Codici"])
        self.assertIn("codici", excluded)