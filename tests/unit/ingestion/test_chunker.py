"""Tests for ingestion chunker."""

from __future__ import annotations

import unittest

from normattiva.ingestion.chunker import (
    chunk_by_article,
    chunk_by_section,
    extract_article_from_body,
    normalize_article_num,
    parse_articles_from_text,
)

SAMPLE = """**Art. 10**

Primo articolo.

**Art. 20**

Secondo articolo.
"""


class ChunkerTests(unittest.TestCase):
    def test_normalize_article_num(self) -> None:
        self.assertEqual(normalize_article_num("1117 – bis"), "1117-bis")

    def test_parse_articles_from_text(self) -> None:
        arts = parse_articles_from_text(SAMPLE)
        self.assertEqual(len(arts), 2)
        self.assertIn("Primo", arts[0]["text"])

    def test_extract_article_fuzzy_suffix(self) -> None:
        found = extract_article_from_body(SAMPLE, "10")
        self.assertIsNotNone(found)
        self.assertIn("Primo", found[1])

    def test_chunk_by_article(self) -> None:
        chunks = chunk_by_article({"body_text": SAMPLE, "urn": "x"})
        self.assertGreaterEqual(len(chunks), 2)
        self.assertEqual(chunks[0]["chunk_type"], "article")

    def test_chunk_by_section_delegates(self) -> None:
        self.assertEqual(
            chunk_by_section({"body_text": SAMPLE})[0]["chunk_type"],
            "article",
        )

    def test_empty_text(self) -> None:
        self.assertEqual(parse_articles_from_text(""), [])
        chunks = chunk_by_article({"body_text": ""})
        self.assertEqual(chunks[0]["chunk_type"], "full_act")

    def test_plain_heading_fallback(self) -> None:
        body = "Art. 7. Testo senza markdown marker."
        arts = parse_articles_from_text(body)
        self.assertEqual(len(arts), 1)
        self.assertIn("Testo", arts[0]["text"])