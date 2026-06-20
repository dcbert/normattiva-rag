"""Tests for consolidated-code validation."""

from __future__ import annotations

import unittest

from normattiva.ingestion.validate import (
    is_incomplete_consolidated_code,
    validation_warning,
)


class ValidateTests(unittest.TestCase):
    def test_complete_codice_civile_not_flagged(self) -> None:
        parsed = {
            "titolo": "Approvazione del testo del Codice civile.",
            "codice_redazionale": "042U0262",
            "articles": [{"text": "x" * 60_000} for _ in range(150)],
        }
        self.assertFalse(is_incomplete_consolidated_code(parsed, raw_xml_size=500_000))

    def test_incomplete_codice_flagged(self) -> None:
        parsed = {
            "titolo": "Approvazione del testo del Codice civile.",
            "codice_redazionale": "042U0262",
            "articles": [{"text": "short"}],
        }
        self.assertTrue(is_incomplete_consolidated_code(parsed, raw_xml_size=200_000))

    def test_non_code_not_flagged(self) -> None:
        parsed = {"titolo": "Legge ordinaria", "articles": []}
        self.assertFalse(is_incomplete_consolidated_code(parsed))

    def test_validation_warning_message(self) -> None:
        parsed = {
            "titolo": "codice civile",
            "articles": [{"text": "x"}],
        }
        msg = validation_warning(parsed, raw_xml_size=150_000)
        self.assertIsNotNone(msg)
        self.assertIn("Incomplete consolidated", msg)

    def test_parse_error_skipped(self) -> None:
        self.assertFalse(is_incomplete_consolidated_code({"error": "fail"}))

    def test_few_articles_low_text_flagged(self) -> None:
        parsed = {
            "titolo": "codice civile",
            "codice_redazionale": "042U0262",
            "articles": [{"text": "x"}],
        }
        self.assertTrue(is_incomplete_consolidated_code(parsed))

    def test_large_complete_code_not_flagged_without_xml(self) -> None:
        parsed = {
            "titolo": "codice civile",
            "articles": [{"text": "x" * 1000} for _ in range(10)],
        }
        self.assertFalse(is_incomplete_consolidated_code(parsed))

    def test_validation_warning_none_when_complete(self) -> None:
        parsed = {"titolo": "Legge", "articles": [{"text": "ok"}]}
        self.assertIsNone(validation_warning(parsed))