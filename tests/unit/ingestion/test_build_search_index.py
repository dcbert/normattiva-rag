"""Tests for FTS index build script."""

from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path

from normattiva.ingestion.build_search_index import build_search_index


def _seed_corpus(base: Path, *, slug: str = "Test_Codici", display: str = "Test Codici") -> None:
    coll = base / slug
    rel = "acts/stato/a.md"
    (coll / rel).parent.mkdir(parents=True)
    (coll / rel).write_text("# Act\n\n**Art. 1**\n\nTesto.\n", encoding="utf-8")
    acts = [{"urn": "urn:x", "titolo": "T", "file": rel}]
    (coll / "index.json").write_text(json.dumps({"acts": acts}), encoding="utf-8")
    (base / "manifest.json").write_text(
        json.dumps({
            "collections": {
                slug: {
                    "display_name": display,
                    "index_file": f"{slug}/index.json",
                    "act_count": 1,
                }
            }
        }),
        encoding="utf-8",
    )


class BuildSearchIndexTests(unittest.TestCase):
    def test_build_all_collections(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            _seed_corpus(base)
            count = build_search_index(processed_dir=base)
            self.assertEqual(count, 1)
            manifest = json.loads((base / "manifest.json").read_text(encoding="utf-8"))
            self.assertEqual(manifest["search_index"]["acts_indexed"], 1)
            self.assertTrue((base / "search.db").exists())

    def test_build_single_collection_by_display_name(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            _seed_corpus(base, slug="Codici", display="Codici Display")
            count = build_search_index(collection="Codici Display", processed_dir=base)
            self.assertEqual(count, 1)

    def test_unknown_collection_exits(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            (base / "manifest.json").write_text('{"collections": {}}', encoding="utf-8")
            with self.assertRaises(SystemExit):
                build_search_index(collection="Missing", processed_dir=base)

    def test_skips_missing_index_file(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            slug = "Empty"
            (base / "manifest.json").write_text(
                json.dumps({
                    "collections": {
                        slug: {"display_name": slug, "index_file": f"{slug}/index.json"}
                    }
                }),
                encoding="utf-8",
            )
            count = build_search_index(processed_dir=base)
            self.assertEqual(count, 0)