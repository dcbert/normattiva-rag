"""Tests for index.json body stripping."""

from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path

from normattiva.ingestion.strip_index_bodies import strip_collection_index


class StripIndexBodiesTests(unittest.TestCase):
    def test_strips_embedded_bodies(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            coll = Path(tmp)
            index = {
                "acts": [
                    {"urn": "a", "body": "long text"},
                    {"urn": "b", "titolo": "no body"},
                ]
            }
            (coll / "index.json").write_text(json.dumps(index), encoding="utf-8")
            removed = strip_collection_index(coll)
            self.assertEqual(removed, 1)
            updated = json.loads((coll / "index.json").read_text(encoding="utf-8"))
            self.assertNotIn("body", updated["acts"][0])

    def test_missing_index_returns_zero(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            self.assertEqual(strip_collection_index(Path(tmp)), 0)

    def test_no_bodies_returns_zero(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            coll = Path(tmp)
            (coll / "index.json").write_text(
                json.dumps({"acts": [{"urn": "x"}]}), encoding="utf-8"
            )
            self.assertEqual(strip_collection_index(coll), 0)

    def test_main_strips_all_collections(self) -> None:
        from unittest import mock

        from normattiva.ingestion import strip_index_bodies as sib

        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            coll = base / "Codici"
            coll.mkdir()
            (coll / "index.json").write_text(
                json.dumps({"acts": [{"urn": "x", "body": "text"}]}), encoding="utf-8"
            )
            with mock.patch.object(sib, "PROCESSED_DIR", base):
                with mock.patch("sys.argv", ["strip_index_bodies"]):
                    sib.main()
            updated = json.loads((coll / "index.json").read_text(encoding="utf-8"))
            self.assertNotIn("body", updated["acts"][0])