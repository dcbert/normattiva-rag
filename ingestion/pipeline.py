"""Main ingestion pipeline orchestrator.

Filesystem layout:
  data/processed/
    manifest.json
    <Collection_Slug>/
      index.json
      acts/
        <emettitore>/<tipo>/<year>/<date>_n<numero>.md
"""

import argparse
import json
import os
from datetime import datetime, timezone
from pathlib import Path
from typing import Dict, List, Optional

from tqdm import tqdm

from .akn_parser import convert_to_markdown_with_frontmatter, parse_akn_bytes
from .collections import merge_collections_by_name
from .normattiva_client import NormattivaClient
from .truncated_fallback import (
    extract_act_identifiers,
    extract_urn_from_raw,
    is_truncated_parse_error,
    is_zip_xml_truncated,
    parse_dettaglio_atto,
)
from .paths import (
    act_output_path,
    act_year,
    collection_slug,
    emettitore_label,
    tipo_slug,
    unique_path,
)


PROCESSED_DIR = Path(os.getenv("PROCESSED_DIR", "./data/processed"))
DATA_DIR = Path(os.getenv("DATA_DIR", "./data"))
ERRORS_LOG = DATA_DIR / "ingestion_errors.jsonl"
MANIFEST_FILE = "manifest.json"
INDEX_FILE = "index.json"


def _utc_now() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat()


def _relative(path: Path, base: Path) -> str:
    return str(path.relative_to(base))


def _load_json(path: Path) -> Dict:
    if path.exists():
        return json.loads(path.read_text(encoding="utf-8"))
    return {}


def _write_json(path: Path, data: Dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")


def _log_ingestion_error(
    collection: str,
    source_file: str,
    error: str,
    *,
    errors: Optional[List[Dict]] = None,
) -> None:
    entry = {
        "timestamp": _utc_now(),
        "collection": collection,
        "source_file": source_file,
        "error": error,
    }
    if errors is not None:
        errors.append(entry)
    ERRORS_LOG.parent.mkdir(parents=True, exist_ok=True)
    with ERRORS_LOG.open("a", encoding="utf-8") as f:
        f.write(json.dumps(entry, ensure_ascii=False) + "\n")


def _index_entry(parsed: Dict, md_path: Path, collection_dir: Path) -> Dict:
    urn = parsed.get("urn")
    return {
        "urn": urn,
        "titolo": parsed.get("titolo"),
        "tipo": parsed.get("tipo"),
        "tipo_slug": tipo_slug(parsed.get("tipo")),
        "emettitore": emettitore_label(urn),
        "numero": parsed.get("numero"),
        "data_emanazione": parsed.get("data_emanazione"),
        "year": act_year(parsed.get("data_emanazione")),
        "codice_redazionale": parsed.get("codice_redazionale"),
        "file": _relative(md_path, collection_dir),
    }


def _update_manifest(
    collection_name: str,
    collection_dir: Path,
    formato_richiesta: str,
    act_count: int,
    numero_atti: Optional[int],
) -> None:
    manifest_path = PROCESSED_DIR / MANIFEST_FILE
    manifest = _load_json(manifest_path)
    manifest.setdefault("version", 1)
    manifest["updated_at"] = _utc_now()
    collections = manifest.setdefault("collections", {})
    slug = collection_dir.name
    collections[slug] = {
        "display_name": collection_name,
        "path": slug,
        "formato_richiesta": formato_richiesta,
        "act_count": act_count,
        "expected_acts": numero_atti,
        "index_file": _relative(collection_dir / INDEX_FILE, PROCESSED_DIR),
    }
    manifest["total_acts"] = sum(c.get("act_count", 0) for c in collections.values())
    _write_json(manifest_path, manifest)


def _write_collection_index(
    collection_name: str,
    collection_dir: Path,
    formato_richiesta: str,
    entries: List[Dict],
) -> None:
    index = {
        "collection": collection_name,
        "path": collection_dir.name,
        "formato_richiesta": formato_richiesta,
        "updated_at": _utc_now(),
        "act_count": len(entries),
        "structure": "acts/<emettitore>/<tipo>/<year>/<date>_n<numero>.md",
        "acts": entries,
    }
    _write_json(collection_dir / INDEX_FILE, index)


def run_collection_ingestion(
    collection_id: str,
    tipo: str = "V",
    limit: Optional[int] = None,
    *,
    skip_existing: bool = True,
    update: bool = False,
    client: Optional[NormattivaClient] = None,
) -> Path:
    """Download a collection, parse AKN, and save as Markdown files."""
    client = client or NormattivaClient()

    print(f"Starting ingestion for collection: {collection_id} (tipo={tipo})")

    zip_path = client.download_collection(
        collection_id, formato="AKN", tipo=tipo, update=update
    )

    print("Reading AKN files from ZIP...")
    total_in_zip = client.count_akn_xml_members(zip_path)
    print(f"Found {total_in_zip} acts")
    if limit:
        print(f"Limiting to first {limit} acts for testing")

    slug = collection_slug(collection_id)
    collection_dir = PROCESSED_DIR / slug
    acts_dir = collection_dir / "acts"
    acts_dir.mkdir(parents=True, exist_ok=True)

    processed_count = 0
    skipped_count = 0
    error_count = 0
    fallback_count = 0
    index_entries: List[Dict] = []
    errors: List[Dict] = []

    xml_iter = client.iter_akn_xml_members(zip_path)
    progress_total = limit or total_in_zip
    for i, (member_name, raw_xml) in enumerate(
        tqdm(xml_iter, total=progress_total, desc="Processing acts")
    ):
        if limit and i >= limit:
            break
        source_label = f"{zip_path.name}:{member_name}"
        try:
            parsed = parse_akn_bytes(raw_xml, source_label)
            if parsed.get("error"):
                if is_truncated_parse_error(parsed["error"]) or is_zip_xml_truncated(raw_xml):
                    ids = extract_act_identifiers(member_name, raw_xml)
                    if ids:
                        try:
                            atto = client.fetch_dettaglio_atto(
                                ids["codice_redazionale"],
                                ids["data_gu"],
                                formato_richiesta=tipo,
                            )
                            parsed = parse_dettaglio_atto(
                                atto,
                                f"{source_label}#api",
                                urn=extract_urn_from_raw(raw_xml),
                            )
                            fallback_count += 1
                        except Exception as fetch_err:
                            error_count += 1
                            msg = f"Truncated ZIP XML; API fallback failed: {fetch_err}"
                            print(f"\nError processing {member_name}: {msg}")
                            _log_ingestion_error(collection_id, source_label, msg, errors=errors)
                            continue
                    else:
                        error_count += 1
                        msg = f"{parsed['error']} (no identifiers for API fallback)"
                        print(f"\nError parsing {member_name}: {msg}")
                        _log_ingestion_error(collection_id, source_label, msg, errors=errors)
                        continue
                else:
                    error_count += 1
                    msg = parsed["error"]
                    print(f"\nError parsing {member_name}: {msg}")
                    _log_ingestion_error(collection_id, source_label, msg, errors=errors)
                    continue

            md_path = unique_path(act_output_path(collection_dir, parsed))

            if skip_existing and md_path.exists():
                skipped_count += 1
                index_entries.append(_index_entry(parsed, md_path, collection_dir))
                continue

            convert_to_markdown_with_frontmatter(
                parsed,
                md_path,
                collection=collection_id,
                formato_richiesta=tipo,
            )
            processed_count += 1
            index_entries.append(_index_entry(parsed, md_path, collection_dir))

        except Exception as e:
            error_count += 1
            print(f"\nError processing {member_name}: {e}")
            _log_ingestion_error(collection_id, source_label, str(e), errors=errors)
            continue

    _write_collection_index(collection_id, collection_dir, tipo, index_entries)
    _update_manifest(
        collection_id,
        collection_dir,
        tipo,
        len(index_entries),
        numero_atti=total_in_zip if not limit else None,
    )

    print(
        f"\n✓ Ingestion complete for {collection_id}: "
        f"{processed_count} new, {fallback_count} via API fallback, {skipped_count} skipped, "
        f"{error_count} errors, {len(index_entries)} total acts in {collection_dir}"
    )
    if errors:
        print(f"  Errors logged to {ERRORS_LOG}")
    return collection_dir


def run_all_collections(
    limit: Optional[int] = None,
    skip_existing: bool = True,
    exclude: Optional[List[str]] = None,
    update: bool = False,
) -> None:
    """Download and process all predefined Normattiva collections."""
    client = NormattivaClient()
    raw = client.list_predefined_collections()
    collections = merge_collections_by_name(raw)
    exclude_set = {name.strip().lower() for name in (exclude or [])}

    selected = [
        c for c in collections
        if c["nomeCollezione"].strip().lower() not in exclude_set
    ]

    print(f"Ingesting {len(selected)} collections into {PROCESSED_DIR}")
    total_expected = sum(c.get("numeroAtti") or 0 for c in selected)
    print(f"Expected acts (API counts): {total_expected:,}")

    failures: List[str] = []
    for i, collection in enumerate(selected, start=1):
        name = collection["nomeCollezione"]
        tipo = collection["formatoCollezione"]
        expected = collection.get("numeroAtti")
        print(f"\n[{i}/{len(selected)}] {name} (tipo={tipo}, ~{expected:,} acts)")
        try:
            run_collection_ingestion(
                name,
                tipo=tipo,
                limit=limit,
                skip_existing=skip_existing,
                update=update,
                client=client,
            )
        except Exception as e:
            print(f"✗ Failed collection {name}: {e}")
            failures.append(name)

    if failures:
        print(f"\nCompleted with {len(failures)} failure(s): {', '.join(failures)}")
    else:
        print("\n✓ All collections ingested successfully")


def main():
    parser = argparse.ArgumentParser(description="Normattiva RAG Filesystem Ingestion")
    parser.add_argument(
        "--collection",
        help="Collection name (e.g. 'Codici', 'Decreti Legislativi')",
    )
    parser.add_argument("--all", action="store_true", help="Ingest all 23 predefined collections")
    parser.add_argument("--tipo", default=None, choices=["V", "O", "M"],
                        help="Formato richiesta (default: auto per collection, or V)")
    parser.add_argument("--limit", type=int, default=None, help="Process only first N acts per collection")
    parser.add_argument("--no-skip-existing", action="store_true",
                        help="Re-process acts even if markdown already exists")
    parser.add_argument(
        "--update",
        action="store_true",
        help="Re-download ZIP files even if a cached copy exists in data/raw/",
    )
    parser.add_argument(
        "--exclude",
        nargs="*",
        default=[],
        help="Collection names to skip when using --all",
    )
    args = parser.parse_args()

    if args.all:
        run_all_collections(
            limit=args.limit,
            skip_existing=not args.no_skip_existing,
            exclude=args.exclude,
            update=args.update,
        )
        return

    if not args.collection:
        parser.error("Provide --collection NAME or use --all")

    run_collection_ingestion(
        collection_id=args.collection,
        tipo=args.tipo or "V",
        limit=args.limit,
        skip_existing=not args.no_skip_existing,
        update=args.update,
    )


if __name__ == "__main__":
    main()