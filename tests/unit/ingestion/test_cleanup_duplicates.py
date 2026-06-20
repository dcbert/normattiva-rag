"""Tests for duplicate markdown cleanup."""

from __future__ import annotations

import tempfile
import unittest
from pathlib import Path
from unittest import mock

from normattiva.ingestion import cleanup_duplicates as cd


class CleanupDuplicatesTests(unittest.TestCase):
    def test_renames_orphan_suffix_file(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            dup = base / "act__2.md"
            dup.write_text("content", encoding="utf-8")
            with mock.patch.object(cd, "PROCESSED_DIR", base):
                renamed, removed = cd.cleanup_duplicates()
            self.assertEqual(renamed, 1)
            self.assertEqual(removed, 0)
            self.assertTrue((base / "act.md").exists())
            self.assertFalse(dup.exists())

    def test_removes_duplicate_when_canonical_exists(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            (base / "act.md").write_text("canonical", encoding="utf-8")
            dup = base / "act__3.md"
            dup.write_text("duplicate", encoding="utf-8")
            with mock.patch.object(cd, "PROCESSED_DIR", base):
                renamed, removed = cd.cleanup_duplicates()
            self.assertEqual(renamed, 0)
            self.assertEqual(removed, 1)
            self.assertFalse(dup.exists())

    def test_dry_run_does_not_modify(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            dup = base / "act__2.md"
            dup.write_text("content", encoding="utf-8")
            with mock.patch.object(cd, "PROCESSED_DIR", base):
                renamed, removed = cd.cleanup_duplicates(dry_run=True)
            self.assertEqual(renamed, 1)
            self.assertTrue(dup.exists())