"""Tests for high-level law retrieval."""

from __future__ import annotations

import pytest

from normattiva.core.retrieval import filesystem, law


def test_retrieve_law_with_body(mini_corpus, monkeypatch) -> None:
    processed_dir, urn = mini_corpus
    monkeypatch.setattr(filesystem, "PROCESSED_DIR", processed_dir)

    result = law.retrieve_law(urn)
    assert result["urn"] == urn
    assert "condomino" in result["testo"].lower()


def test_retrieve_law_metadata_only(mini_corpus, monkeypatch) -> None:
    processed_dir, urn = mini_corpus
    monkeypatch.setattr(filesystem, "PROCESSED_DIR", processed_dir)

    result = law.retrieve_law(urn, include_body=False)
    assert result["titolo"] == "Test Codice"
    assert "testo" not in result


def test_retrieve_law_not_found(monkeypatch) -> None:
    monkeypatch.setattr(filesystem, "PROCESSED_DIR", "/nonexistent/path")
    result = law.retrieve_law("urn:nir:stato:legge:2099-01-01;1")
    assert result.get("error") == "Law not found"


def test_retrieve_law_article(mini_corpus, monkeypatch) -> None:
    processed_dir, urn = mini_corpus
    monkeypatch.setattr(filesystem, "PROCESSED_DIR", processed_dir)

    result = law.retrieve_law_article(urn, "1117", include_commas=True)
    assert result["article_num"] == "1117"
    assert len(result.get("commas", [])) >= 2


def test_retrieve_law_article_not_found(mini_corpus, monkeypatch) -> None:
    processed_dir, urn = mini_corpus
    monkeypatch.setattr(filesystem, "PROCESSED_DIR", processed_dir)

    result = law.retrieve_law_article(urn, "9999")
    assert result.get("error") == "Article not found in document"


def test_get_consolidated_article(mini_corpus, monkeypatch) -> None:
    processed_dir, urn = mini_corpus
    monkeypatch.setattr(filesystem, "PROCESSED_DIR", processed_dir)

    result = law.get_consolidated_article(urn, "1117")
    assert result["consolidated"] is True
    assert result["article_num"] == "1117"
    assert result["total_articles"] >= 2