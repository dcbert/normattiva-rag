"""Extended SearchEngine and helper coverage."""

from __future__ import annotations

import json
import logging
from pathlib import Path

import pytest

from normattiva.core.search.engine import (
    ActRecord,
    FTSDatabase,
    SearchCatalog,
    SearchEngine,
    _apply_collection_boost,
    _collection_matches_record,
    _format_search_kv,
    _fts_group_expr,
    _fts_query,
    _fts_row_from_entry,
    _log_search,
    _parse_frontmatter_and_content,
    _score_legal_reference,
    _score_metadata_match,
    _should_scan_metadata,
    _should_use_fts,
    get_last_search_stats,
    index_collection_entries,
)
from normattiva.core.search.legal_query import (
    abrogated_collection_slug,
    codici_collection_slug,
    parse_legal_query,
)
from tests.conftest import CC_URN, SAMPLE_MARKDOWN


def _record(**overrides) -> ActRecord:
    base = dict(
        urn=CC_URN,
        titolo="Test Codice",
        tipo="REGIO DECRETO",
        emettitore="stato",
        numero="262",
        data_emanazione="1942-03-16",
        year="1942",
        codice_redazionale="042U0262",
        collection_slug="Test_Codici",
        collection_name="Test Codici",
        file_path="/tmp/x.md",
        vigente=True,
    )
    base.update(overrides)
    return ActRecord(**base)


def test_format_search_kv_and_log(caplog) -> None:
    rendered = _format_search_kv({"q": "hello world", "n": 3, "ok": True, "x": None})
    assert "hello world" in rendered
    assert "true" in rendered
    with caplog.at_level(logging.INFO, logger="normattiva.search"):
        _log_search({"query": "test", "returned": 1, "top_hits": [{"titolo": "Act", "score": 0.9}]})
    assert any("search" in r.message for r in caplog.records)


def test_metadata_scoring_branches() -> None:
    rec = _record(titolo="Legge sul condominio", tipo="legge")
    assert _score_metadata_match("condominio", rec) > 0
    assert _score_metadata_match("condominio revoca", rec) > 0
    assert _score_metadata_match("zzz", rec) == 0.0
    assert _score_metadata_match(CC_URN, _record()) >= 0.8

    hints = parse_legal_query("legge 220/2012")
    assert _score_legal_reference(_record(urn="urn:nir:stato:legge:2012-12-11;220", numero="220", year="2012"), hints) > 0.9


def test_collection_boost_variants() -> None:
    codici = _record(collection_slug=codici_collection_slug(), titolo="Approvazione del testo del Codice civile.")
    assert _apply_collection_boost(codici, True) > 0.9
    abrog = _record(collection_slug=abrogated_collection_slug(), tipo="legge")
    assert _apply_collection_boost(abrog, True) < _apply_collection_boost(codici, True)
    regol = _record(tipo="regolamento", collection_slug="dpr")
    assert _apply_collection_boost(regol, True) < 0


def test_fts_helpers() -> None:
    assert _fts_group_expr([]) is None
    assert _fts_group_expr(["a"]) is not None
    relaxed = _fts_group_expr(["a", "b", "c", "d", "e"], relaxed=True)
    assert relaxed and " OR " in relaxed
    assert _fts_query("") is None
    assert _fts_query("foo OR bar") is not None


def test_should_scan_and_use_fts() -> None:
    assert _should_scan_metadata(CC_URN, fts_available=True) is True
    assert _should_use_fts(CC_URN, fts_available=True) is False
    assert _should_use_fts("condominio amministratore", fts_available=True) is True
    hints = parse_legal_query("art. 1117 codice civile")
    assert _should_scan_metadata("codice", fts_available=True, hints=hints) is True


def test_collection_matches_record() -> None:
    rec = _record(collection_slug="Test_Codici", collection_name="Test Codici")
    assert _collection_matches_record(rec, "test codici") is True
    assert _collection_matches_record(rec, "missing") is False


def test_catalog_directory_fallback(tmp_path: Path) -> None:
    coll = tmp_path / "Solo_Dir"
    coll.mkdir()
    (coll / "index.json").write_text(
        json.dumps({"collection": "Solo Dir", "act_count": 0, "acts": []}),
        encoding="utf-8",
    )
    catalog = SearchCatalog(tmp_path)
    collections = catalog.list_collections()
    assert len(collections) == 1
    assert collections[0]["display_name"] == "Solo Dir"


def test_search_filters_and_snippets(search_engine: SearchEngine, mini_corpus) -> None:
    processed_dir, urn = mini_corpus
    hits = search_engine.search("condomino", limit=5, collection="Test Codici")
    assert hits
    assert hits[0]["urn"] == urn

    stats = get_last_search_stats()
    assert stats.get("returned", 0) >= 1

    urn_hits = search_engine.search(CC_URN, limit=1)
    assert urn_hits[0]["urn"] == urn


def test_search_without_fts(tmp_path: Path) -> None:
    coll = tmp_path / "C"
    rel = "acts/a.md"
    (coll / rel).parent.mkdir(parents=True)
    (coll / rel).write_text(SAMPLE_MARKDOWN, encoding="utf-8")
    acts = [{"urn": CC_URN, "titolo": "Test Codice", "file": rel, "vigente": True}]
    (coll / "index.json").write_text(json.dumps({"acts": acts}), encoding="utf-8")
    (tmp_path / "manifest.json").write_text(
        json.dumps({"collections": {"C": {"display_name": "C", "index_file": "C/index.json"}}}),
        encoding="utf-8",
    )
    engine = SearchEngine(tmp_path)
    hits = engine.search("Test Codice", limit=3)
    assert hits


def test_get_file_by_urn_errors(search_engine: SearchEngine) -> None:
    assert search_engine.get_file_by_urn("urn:missing") is None


def test_parse_frontmatter_error(tmp_path: Path) -> None:
    bad = tmp_path / "bad.md"
    bad.write_bytes(b"\xff\xfe")
    parsed = _parse_frontmatter_and_content(bad)
    assert "error" in parsed


def test_fts_row_from_entry_missing_file(tmp_path: Path) -> None:
    assert _fts_row_from_entry("C", tmp_path, {"urn": "x", "file": "missing.md"}) is None


def test_fts_database_empty_batch(tmp_path: Path) -> None:
    fts = FTSDatabase(tmp_path)
    fts.initialize()
    fts.upsert_batch([])
    fts.remove_collection("none")
    assert fts.search("test", limit=1) == []


def test_index_collection_entries_with_progress(mini_corpus) -> None:
    processed_dir, _ = mini_corpus
    coll = processed_dir / "Test_Codici"
    acts = json.loads((coll / "index.json").read_text(encoding="utf-8"))["acts"]
    count = index_collection_entries(
        "Test_Codici",
        coll,
        acts,
        replace_collection=True,
        show_progress=True,
    )
    assert count == 1


def test_load_collection_index(search_engine: SearchEngine) -> None:
    idx = search_engine.catalog.load_collection_index("Test Codici")
    assert idx is not None
    assert idx["act_count"] == 1