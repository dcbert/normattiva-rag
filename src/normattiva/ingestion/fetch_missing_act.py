"""Fetch individual acts missing from bulk ZIP exports via Normattiva API."""

from __future__ import annotations

import argparse
import json
import os
from datetime import datetime, timezone
from pathlib import Path
from typing import Dict, List, Optional

from .akn_parser import convert_to_markdown_with_frontmatter
from .normattiva_client import NormattivaClient
from .paths import act_output_path, collection_slug, resolve_act_path
from .pipeline import (
    INDEX_FILE,
    MANIFEST_FILE,
    PROCESSED_DIR,
    _index_entry,
    _relative,
    _update_manifest,
    _update_search_index,
    _utc_now,
    _write_json,
)
from .truncated_fallback import parse_dettaglio_atto


# Acts known to be absent from cached OpenData ZIPs.
DEFAULT_MISSING_ACTS: List[Dict[str, str]] = [
    {
        "codice_redazionale": "012G0241",
        "data_gu": "2012-12-17",
        "collection": "DL e leggi di conversione",
        "formato_richiesta": "V",
        "urn": "urn:nir:stato:legge:2012-12-11;220",
        "titolo_hint": "Legge 11 dicembre 2012, n. 220 (riforma condominio)",
    },
]


def _load_json(path: Path) -> Dict:
    if path.exists():
        return json.loads(path.read_text(encoding="utf-8"))
    return {}


def fetch_and_ingest_act(
    *,
    codice_redazionale: str,
    data_gu: str,
    collection_name: str,
    formato_richiesta: str = "V",
    urn: Optional[str] = None,
    processed_dir: Path = PROCESSED_DIR,
    skip_existing: bool = True,
) -> Dict:
    """Fetch one act from dettaglio-atto and write markdown + index/manifest updates."""
    slug = collection_slug(collection_name)
    collection_dir = processed_dir / slug
    collection_dir.mkdir(parents=True, exist_ok=True)

    client = NormattivaClient()
    atto = client.fetch_dettaglio_atto(
        codice_redazionale,
        data_gu,
        formato_richiesta=formato_richiesta,
    )
    parsed = parse_dettaglio_atto(
        atto,
        f"api:{codice_redazionale}",
        urn=urn,
    )
    if urn and not parsed.get("urn"):
        parsed["urn"] = urn

    md_path = resolve_act_path(
        act_output_path(collection_dir, parsed),
        overwrite=not skip_existing,
    )
    if skip_existing and md_path.exists():
        return {
            "status": "skipped",
            "urn": parsed.get("urn"),
            "file": str(md_path),
        }

    convert_to_markdown_with_frontmatter(
        parsed,
        md_path,
        collection=collection_name,
        formato_richiesta=formato_richiesta,
    )

    entry = _index_entry(parsed, md_path, collection_dir)
    index_path = collection_dir / INDEX_FILE
    index = _load_json(index_path)
    acts = index.get("acts", [])
    acts = [a for a in acts if a.get("codice_redazionale") != codice_redazionale]
    acts.append(entry)
    _write_json(
        index_path,
        {
            "collection": collection_name,
            "path": slug,
            "formato_richiesta": formato_richiesta,
            "updated_at": _utc_now(),
            "act_count": len(acts),
            "structure": "acts/<emettitore>/<tipo>/<year>/<date>_n<numero>.md",
            "acts": acts,
        },
    )

    _update_manifest(
        collection_name,
        collection_dir,
        formato_richiesta,
        len(acts),
        numero_atti=None,
    )
    _update_search_index(slug, collection_dir, [entry], incremental=True, insert_only=False)

    return {
        "status": "ingested",
        "urn": parsed.get("urn"),
        "titolo": parsed.get("titolo"),
        "file": _relative(md_path, collection_dir),
        "articles": len(parsed.get("articles") or []),
    }


def fetch_default_missing_acts(
    *,
    processed_dir: Path = PROCESSED_DIR,
    skip_existing: bool = True,
) -> List[Dict]:
    results = []
    for spec in DEFAULT_MISSING_ACTS:
        results.append(
            fetch_and_ingest_act(
                codice_redazionale=spec["codice_redazionale"],
                data_gu=spec["data_gu"],
                collection_name=spec["collection"],
                formato_richiesta=spec.get("formato_richiesta", "V"),
                urn=spec.get("urn"),
                processed_dir=processed_dir,
                skip_existing=skip_existing,
            )
        )
    return results


def main() -> None:
    parser = argparse.ArgumentParser(description="Fetch acts missing from bulk ZIP exports")
    parser.add_argument("--codice", help="Codice redazionale, e.g. 012G0241")
    parser.add_argument("--data-gu", help="G.U. date YYYY-MM-DD")
    parser.add_argument("--collection", default="DL e leggi di conversione")
    parser.add_argument("--urn")
    parser.add_argument("--tipo", default="V", choices=["V", "O", "M"])
    parser.add_argument("--defaults", action="store_true", help="Fetch known missing core acts")
    parser.add_argument("--no-skip-existing", action="store_true")
    args = parser.parse_args()

    processed_dir = Path(os.getenv("PROCESSED_DIR", "./data/processed"))

    if args.defaults:
        results = fetch_default_missing_acts(
            processed_dir=processed_dir,
            skip_existing=not args.no_skip_existing,
        )
        for row in results:
            print(json.dumps(row, ensure_ascii=False))
        return

    if not args.codice or not args.data_gu:
        parser.error("Provide --codice and --data-gu, or use --defaults")

    result = fetch_and_ingest_act(
        codice_redazionale=args.codice,
        data_gu=args.data_gu,
        collection_name=args.collection,
        formato_richiesta=args.tipo,
        urn=args.urn,
        processed_dir=processed_dir,
        skip_existing=not args.no_skip_existing,
    )
    print(json.dumps(result, ensure_ascii=False))


if __name__ == "__main__":
    main()