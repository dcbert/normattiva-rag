"""Tests for filesystem retrieval facade."""

from __future__ import annotations

import pytest

from normattiva.core.retrieval import filesystem


def test_list_collections(mini_corpus, monkeypatch) -> None:
    processed_dir, _ = mini_corpus
    monkeypatch.setattr(filesystem, "PROCESSED_DIR", processed_dir)
    collections = filesystem.list_ingested_collections()
    assert len(collections) == 1
    assert collections[0]["act_count"] == 1


def test_get_file_and_article(mini_corpus, monkeypatch) -> None:
    processed_dir, urn = mini_corpus
    monkeypatch.setattr(filesystem, "PROCESSED_DIR", processed_dir)

    doc = filesystem.get_file_by_urn(urn)
    assert doc is not None
    assert "body" in doc

    art = filesystem.get_article_by_urn(urn, "1117")
    assert art is not None
    assert art["article_num"] == "1117"


def test_list_act_articles(mini_corpus, monkeypatch) -> None:
    processed_dir, urn = mini_corpus
    monkeypatch.setattr(filesystem, "PROCESSED_DIR", processed_dir)
    articles = filesystem.list_act_articles(urn)
    assert len(articles) >= 2


def test_get_act_metadata(mini_corpus, monkeypatch) -> None:
    processed_dir, urn = mini_corpus
    monkeypatch.setattr(filesystem, "PROCESSED_DIR", processed_dir)
    meta = filesystem.get_act_metadata(urn)
    assert meta is not None
    assert meta["titolo"] == "Test Codice"
    assert meta["codice_redazionale"] == "042U0262"


def test_search_laws_v2(mini_corpus, monkeypatch) -> None:
    processed_dir, urn = mini_corpus
    monkeypatch.setattr(filesystem, "PROCESSED_DIR", processed_dir)
    out = filesystem.search_laws_v2("Test Codice", limit=5)
    assert out["count"] >= 1
    assert out["results"][0]["urn"] == urn


def test_search_articles(mini_corpus, monkeypatch) -> None:
    processed_dir, _ = mini_corpus
    monkeypatch.setattr(filesystem, "PROCESSED_DIR", processed_dir)
    hits = filesystem.search_articles("condomino", limit=5)
    assert len(hits) >= 1


def test_load_manifest(mini_corpus) -> None:
    processed_dir, _ = mini_corpus
    manifest = filesystem.load_manifest(processed_dir)
    assert "collections" in manifest


def test_warmup(mini_corpus, monkeypatch) -> None:
    processed_dir, _ = mini_corpus
    monkeypatch.setattr(filesystem, "PROCESSED_DIR", processed_dir)
    stats = filesystem.warmup_search_index(processed_dir)
    assert stats["acts"] == 1