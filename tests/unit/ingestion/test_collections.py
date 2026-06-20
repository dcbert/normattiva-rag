"""Tests for collection merge helpers."""

from __future__ import annotations

import unittest

from normattiva.ingestion.collections import merge_collections_by_name, pick_formato_richiesta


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