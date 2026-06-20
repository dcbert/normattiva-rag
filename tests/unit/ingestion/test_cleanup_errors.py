"""Tests for ingestion error log cleanup."""

from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from normattiva.ingestion import cleanup_errors as ce


class CleanupErrorsTests(unittest.TestCase):
    def _write_log(self, path: Path, entries: list) -> None:
        path.write_text(
            "".join(json.dumps(e, ensure_ascii=False) + "\n" for e in entries),
            encoding="utf-8",
        )

    def test_no_log_file(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            missing = Path(tmp) / "missing.jsonl"
            with mock.patch.object(ce, "ERRORS_LOG", missing):
                with mock.patch("sys.argv", ["cleanup_errors"]):
                    with mock.patch("builtins.print") as printed:
                        ce.main()
                        printed.assert_called_with("No error log found.")

    def test_drop_truncated_errors(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            log = Path(tmp) / "errors.jsonl"
            self._write_log(log, [
                {"collection": "Codici", "error": "XML truncated at 1MB"},
                {"collection": "Codici", "error": "parse failed"},
            ])
            with mock.patch.object(ce, "ERRORS_LOG", log):
                with mock.patch(
                    "sys.argv",
                    ["cleanup_errors", "--drop-truncated"],
                ):
                    ce.main()
            kept = [json.loads(l) for l in log.read_text(encoding="utf-8").splitlines() if l]
            self.assertEqual(len(kept), 1)
            self.assertIn("parse failed", kept[0]["error"])

    def test_filter_by_collection_dry_run(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            log = Path(tmp) / "errors.jsonl"
            self._write_log(log, [
                {"collection": "Codici", "error": "e1"},
                {"collection": "Leggi", "error": "e2"},
            ])
            with mock.patch.object(ce, "ERRORS_LOG", log):
                with mock.patch("sys.argv", ["cleanup_errors", "--collection", "Codici", "--dry-run"]):
                    ce.main()
            lines = log.read_text(encoding="utf-8").strip().splitlines()
            self.assertEqual(len(lines), 2)