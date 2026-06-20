"""Tests for article_parser module."""

from __future__ import annotations

import unittest

from normattiva.core.articles.parser import (
    extract_article_from_body_v2,
    parse_articles_with_offsets,
    parse_commas,
)


SAMPLE_BODY = """# Codice civile

**Art. 1117** — Diritti e obblighi

1. Ciascun condomino ha diritto di servirsi della cosa comune.
2. Nessuno può arrecare pregiudizio.

**Art. 1118** — Uso della cosa comune

Il condomino può servirsi della cosa comune.
"""


class ArticleParserTests(unittest.TestCase):
    def test_parse_articles_with_offsets(self) -> None:
        articles = parse_articles_with_offsets(SAMPLE_BODY)
        self.assertEqual(len(articles), 2)
        self.assertEqual(articles[0].article_num, "1117")
        self.assertIn("condomino", articles[0].text.lower())
        self.assertGreater(articles[0].char_count, 50)

    def test_extract_article_exact_match(self) -> None:
        result = extract_article_from_body_v2(SAMPLE_BODY, "1117")
        self.assertIsNotNone(result)
        art, all_arts = result
        self.assertEqual(art.article_num, "1117")
        self.assertEqual(len(all_arts), 2)

    def test_extract_article_no_fuzzy_false_positive(self) -> None:
        result = extract_article_from_body_v2(SAMPLE_BODY, "111")
        self.assertIsNone(result)

    def test_parse_commas(self) -> None:
        text = "1. Primo comma.\n2. Secondo comma."
        commas = parse_commas(text)
        self.assertEqual(len(commas), 2)
        self.assertEqual(commas[0]["id"], "1")

    def test_parse_commas_empty_when_no_numbering(self) -> None:
        self.assertEqual(parse_commas("Testo senza commi numerati."), [])

    def test_plain_text_single_article_fallback(self) -> None:
        body = "Art. 99. Unico articolo senza markdown."
        articles = parse_articles_with_offsets(body)
        self.assertEqual(len(articles), 1)
        self.assertEqual(articles[0].article_num, "99")

    def test_compound_article_number(self) -> None:
        body = "**Art. 10-2**\n\nTesto articolo composto."
        articles = parse_articles_with_offsets(body)
        self.assertEqual(articles[0].article_num, "10-2")

    def test_empty_body_returns_empty(self) -> None:
        self.assertEqual(parse_articles_with_offsets(""), [])
        self.assertEqual(parse_commas(""), [])

    def test_heading_extracted_from_em_dash(self) -> None:
        body = "**Art. 5** — Titolo breve\n\nCorpo articolo."
        articles = parse_articles_with_offsets(body)
        self.assertIn("Titolo", articles[0].heading)


if __name__ == "__main__":
    unittest.main()