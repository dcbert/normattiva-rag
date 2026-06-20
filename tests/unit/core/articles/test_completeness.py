"""Tests for article completeness assessment."""

from __future__ import annotations

import unittest

from normattiva.core.articles.completeness import assess_article_completeness

COMPLETE_BODY = """**Art. 1** — Test

1. Primo comma completo.
2. Secondo comma completo.

**Art. 2** — Altro

Testo dell'articolo due.
"""

SUSPICIOUS_BODY = """**Art. 1** — Truncato

Testo che termina con truncat
"""


class CompletenessTests(unittest.TestCase):
    def test_complete_body(self) -> None:
        result = assess_article_completeness(COMPLETE_BODY)
        self.assertTrue(result["has_articles"])
        self.assertEqual(result["article_count"], 2)
        self.assertTrue(result["complete"])
        self.assertEqual(result["suspicious_articles"], [])

    def test_suspicious_tail(self) -> None:
        result = assess_article_completeness(SUSPICIOUS_BODY)
        self.assertFalse(result["complete"])
        self.assertIn("1", result["suspicious_articles"])

    def test_empty_body(self) -> None:
        result = assess_article_completeness("")
        self.assertFalse(result["has_articles"])
        self.assertFalse(result["complete"])