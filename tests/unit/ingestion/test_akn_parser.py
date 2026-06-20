"""Tests for consolidated-code AKN parsing."""

from __future__ import annotations

import unittest
import zipfile
from pathlib import Path

from normattiva.ingestion.akn_parser import parse_akn_bytes


RAW_ZIP = Path(__file__).resolve().parents[3] / "data" / "raw" / "Codici_AKN_V.zip"
CC_XML = "REGIO DECRETO_19420316_262/1942-04-04_042U0262_VIGENZA_2026-04-29_V0.xml"


@unittest.skipUnless(RAW_ZIP.exists(), "Codici raw ZIP not available")
class CodiceCivileParserTests(unittest.TestCase):
    def test_codice_civile_extracts_condominium_articles(self) -> None:
        with zipfile.ZipFile(RAW_ZIP) as zf:
            raw = zf.read(CC_XML)
        parsed = parse_akn_bytes(raw, CC_XML)
        self.assertNotIn("error", parsed)
        articles = parsed.get("articles") or []
        self.assertGreater(len(articles), 100)
        nums = " ".join((a.get("num") or "") for a in articles).lower()
        self.assertIn("1117", nums)
        joined = " ".join((a.get("text") or "") for a in articles).lower()
        self.assertIn("condominio", joined)
        self.assertGreater(sum(len(a.get("text") or "") for a in articles), 100_000)


if __name__ == "__main__":
    unittest.main()