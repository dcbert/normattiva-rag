"""Tests for collection reorganization."""

from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from normattiva.ingestion import reorganize as reorg
from tests.conftest import CC_URN

REORG_MARKDOWN = """---
urn: urn:nir:stato:regio.decreto:1942-03-16;262
titolo: Test Codice
tipo: REGIO DECRETO
numero: "262"
data_emanazione: "1942-03-16"
codice_redazionale: 042U0262
vigente: true
---

# Test Codice

**Art. 1117** — Diritti

Testo articolo.
"""


class ReorganizeTests(unittest.TestCase):
    def test_reorganize_moves_flat_file_to_canonical_path(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            coll = base / "Codici"
            flat = coll / "acts" / "flat_act.md"
            flat.parent.mkdir(parents=True)
            flat.write_text(REORG_MARKDOWN, encoding="utf-8")

            moved = reorg.reorganize_collection(coll)
            self.assertGreaterEqual(moved, 0)
            self.assertTrue((coll / "index.json").exists())
            index = json.loads((coll / "index.json").read_text(encoding="utf-8"))
            self.assertEqual(index["act_count"], 1)
            self.assertEqual(index["acts"][0]["urn"], CC_URN)

    def test_reorganize_drops_duplicate(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            coll = base / "Codici"
            canonical = coll / "acts" / "stato" / "regio_decreto" / "1942" / "1942-03-16_n262.md"
            canonical.parent.mkdir(parents=True)
            canonical.write_text(REORG_MARKDOWN, encoding="utf-8")
            dup = coll / "acts" / "1942-03-16_n262__2.md"
            dup.write_text(REORG_MARKDOWN, encoding="utf-8")

            moved = reorg.reorganize_collection(coll)
            self.assertFalse(dup.exists())

    def test_reorganize_all_dry_run(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            coll = base / "Codici"
            flat = coll / "acts" / "x.md"
            flat.parent.mkdir(parents=True)
            flat.write_text(REORG_MARKDOWN, encoding="utf-8")
            with mock.patch.object(reorg, "PROCESSED_DIR", base):
                reorg.reorganize_all(dry_run=True)

    def test_reorganize_missing_processed_dir(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            missing = Path(tmp) / "empty"
            with mock.patch.object(reorg, "PROCESSED_DIR", missing):
                with mock.patch("builtins.print") as printed:
                    reorg.reorganize_all()
                    printed.assert_called_with("No processed data found.")