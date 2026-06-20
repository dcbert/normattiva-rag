"""Integration tests for SearchEngine against a minimal on-disk corpus."""

from __future__ import annotations

import pytest

from normattiva.core.search.engine import SearchEngine, load_manifest, warmup_search_index


@pytest.fixture
def engine(search_engine: SearchEngine) -> SearchEngine:
    return search_engine


def test_catalog_loads_act(engine: SearchEngine, mini_corpus) -> None:
    processed_dir, urn = mini_corpus
    record = engine.catalog.get_by_urn(urn)
    assert record is not None
    assert record.titolo == "Test Codice"
    assert record.vigente is True

    manifest = load_manifest(processed_dir)
    assert "collections" in manifest
    assert engine.catalog.act_count == 1


def test_get_file_by_urn(engine: SearchEngine, mini_corpus) -> None:
    _, urn = mini_corpus
    doc = engine.get_file_by_urn(urn)
    assert doc is not None
    assert "condomino" in doc["body"].lower()


def test_get_article_from_markdown(engine: SearchEngine, mini_corpus) -> None:
    _, urn = mini_corpus
    art = engine.get_article(urn, "1117")
    assert art is not None
    assert art["article_num"] == "1117"
    assert "condomino" in art["text"].lower()


def test_get_article_missing(engine: SearchEngine, mini_corpus) -> None:
    _, urn = mini_corpus
    assert engine.get_article(urn, "9999") is None


def test_act_articles_list(engine: SearchEngine, mini_corpus) -> None:
    _, urn = mini_corpus
    articles = engine.act_articles(urn)
    nums = {a["article_num"] for a in articles}
    assert any("1117" in n for n in nums)
    assert any("1118" in n for n in nums)


def test_search_metadata_hit(engine: SearchEngine, mini_corpus) -> None:
    _, urn = mini_corpus
    hits = engine.search("Test Codice", limit=5)
    assert len(hits) >= 1
    assert hits[0]["urn"] == urn


def test_search_v2_structure(engine: SearchEngine) -> None:
    out = engine.search_v2("art. 1117 codice civile", limit=5)
    assert out["count"] >= 0
    assert "hints" in out
    assert "urn:nir:stato:regio.decreto:1942-03-16;262" in out["hints"]["urns"]


def test_search_articles_fts(engine: SearchEngine) -> None:
    hits = engine.search_articles("condomino", limit=5)
    assert len(hits) >= 1
    assert any(d in hits[0]["article_num"] for d in ("1117", "1118"))


def test_warmup_search_index(mini_corpus) -> None:
    processed_dir, _ = mini_corpus
    stats = warmup_search_index(processed_dir)
    assert stats["acts"] == 1
    assert stats["fts_available"] is True