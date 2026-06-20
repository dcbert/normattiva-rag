"""Pytest configuration and shared fixtures."""

from __future__ import annotations

import json
import sys
from pathlib import Path
from typing import Generator, Tuple

import pytest

_ROOT = Path(__file__).resolve().parents[1]
_SRC = _ROOT / "src"
if str(_SRC) not in sys.path:
    sys.path.insert(0, str(_SRC))

CC_URN = "urn:nir:stato:regio.decreto:1942-03-16;262"

SAMPLE_MARKDOWN = """---
urn: urn:nir:stato:regio.decreto:1942-03-16;262
titolo: Test Codice
tipo: REGIO DECRETO
numero: "262"
data_emanazione: 1942-03-16
codice_redazionale: 042U0262
vigente: true
---

# Test Codice

**Art. 1117** — Diritti e obblighi

1. Ciascun condomino ha diritto di servirsi della cosa comune.
2. Nessuno può arrecare pregiudizio.

**Art. 1118** — Uso della cosa comune

Il condomino può servirsi della cosa comune.
"""


@pytest.fixture(autouse=True)
def _clear_search_engine_cache() -> Generator[None, None, None]:
    from normattiva.core.search.engine import get_search_engine

    get_search_engine.cache_clear()
    yield
    get_search_engine.cache_clear()


@pytest.fixture
def mini_corpus(tmp_path: Path) -> Tuple[Path, str]:
    """Minimal processed corpus: manifest + index + one markdown act + FTS index."""
    from normattiva.core.search.engine import SearchEngine, index_collection_entries

    collection_slug = "Test_Codici"
    coll_dir = tmp_path / collection_slug
    rel_file = "acts/stato/regio_decreto/1942/1942-03-16_n262.md"
    md_path = coll_dir / rel_file
    md_path.parent.mkdir(parents=True, exist_ok=True)
    md_path.write_text(SAMPLE_MARKDOWN, encoding="utf-8")

    acts = [
        {
            "urn": CC_URN,
            "titolo": "Test Codice",
            "tipo": "REGIO DECRETO",
            "numero": "262",
            "data_emanazione": "1942-03-16",
            "year": "1942",
            "codice_redazionali": "042U0262",
            "codice_redazionale": "042U0262",
            "emettitore": "stato",
            "vigente": True,
            "file": rel_file,
        }
    ]
    (coll_dir / "index.json").write_text(
        json.dumps({"collection": "Test Codici", "act_count": 1, "acts": acts}, ensure_ascii=False),
        encoding="utf-8",
    )
    (tmp_path / "manifest.json").write_text(
        json.dumps(
            {
                "collections": {
                    collection_slug: {
                        "display_name": "Test Codici",
                        "path": collection_slug,
                        "act_count": 1,
                        "index_file": f"{collection_slug}/index.json",
                    }
                }
            },
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )

    index_collection_entries(collection_slug, coll_dir, acts, replace_collection=True)
    return tmp_path, CC_URN


@pytest.fixture
def search_engine(mini_corpus: Tuple[Path, str]):
    from normattiva.core.search.engine import SearchEngine

    processed_dir, _urn = mini_corpus
    return SearchEngine(processed_dir)


AMENDING_URN = "urn:nir:stato:legge:2012-12-11;220"
AMENDING_MARKDOWN = """---
urn: urn:nir:stato:legge:2012-12-11;220
titolo: Legge 220/2012
tipo: LEGGE
numero: "220"
data_emanazione: 2012-12-11
codice_redazionale: 012G0241
vigente: true
---

# Legge 220/2012

**Art. 3** — Modifiche al codice civile

1. All'articolo 1117 del codice civile sono apportate le seguenti modificazioni.
2. L'articolo 1129 del codice civile è sostituito dal seguente.
"""


@pytest.fixture
def extended_corpus(tmp_path: Path) -> Tuple[Path, str, str]:
    """Corpus with codice civile + amending legge 220 for amendment/MCP tests."""
    from normattiva.core.search.engine import index_collection_entries

    collection_slug = "Test_Codici"
    coll_dir = tmp_path / collection_slug

    cc_rel = "acts/stato/regio_decreto/1942/1942-03-16_n262.md"
    cc_path = coll_dir / cc_rel
    cc_path.parent.mkdir(parents=True, exist_ok=True)
    cc_path.write_text(SAMPLE_MARKDOWN, encoding="utf-8")

    law_rel = "acts/stato/legge/2012/2012-12-11_n220.md"
    law_path = coll_dir / law_rel
    law_path.parent.mkdir(parents=True, exist_ok=True)
    law_path.write_text(AMENDING_MARKDOWN, encoding="utf-8")

    acts = [
        {
            "urn": CC_URN,
            "titolo": "Test Codice",
            "tipo": "REGIO DECRETO",
            "numero": "262",
            "data_emanazione": "1942-03-16",
            "year": "1942",
            "codice_redazionale": "042U0262",
            "emettitore": "stato",
            "vigente": True,
            "file": cc_rel,
        },
        {
            "urn": AMENDING_URN,
            "titolo": "Legge 220/2012",
            "tipo": "LEGGE",
            "numero": "220",
            "data_emanazione": "2012-12-11",
            "year": "2012",
            "codice_redazionale": "012G0241",
            "emettitore": "stato",
            "vigente": True,
            "file": law_rel,
        },
    ]
    (coll_dir / "index.json").write_text(
        json.dumps({"collection": "Test Codici", "act_count": 2, "acts": acts}, ensure_ascii=False),
        encoding="utf-8",
    )
    (tmp_path / "manifest.json").write_text(
        json.dumps(
            {
                "collections": {
                    collection_slug: {
                        "display_name": "Test Codici",
                        "path": collection_slug,
                        "act_count": 2,
                        "index_file": f"{collection_slug}/index.json",
                    }
                }
            },
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )
    index_collection_entries(collection_slug, coll_dir, acts, replace_collection=True)
    return tmp_path, CC_URN, AMENDING_URN


@pytest.fixture
def patch_processed_dir(extended_corpus: Tuple[Path, str, str], monkeypatch: pytest.MonkeyPatch):
    """Point config + retrieval layer at the extended test corpus."""
    processed_dir, _, _ = extended_corpus
    import normattiva.config as config
    import normattiva.core.retrieval.filesystem as fs
    import normattiva.mcp.tools as mcp_tools

    monkeypatch.setattr(config, "PROCESSED_DIR", processed_dir)
    monkeypatch.setattr(fs, "PROCESSED_DIR", processed_dir)
    monkeypatch.setattr(mcp_tools, "PROCESSED_DIR", processed_dir)
    return processed_dir