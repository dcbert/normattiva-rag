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
from .truncated_recovery import (
    RecoveryResult,
    recover_truncated_acts,
    truncated_act_from_member,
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


def _emit_error(
    collection: str,
    source_file: str,
    error: str,
    *,
    errors: List[Dict],
    console_budget: Dict[str, int],
) -> None:
    _log_ingestion_error(collection, source_file, error, errors=errors)
    limit = 5
    if console_budget.get("printed", 0) < limit:
        print(f"\n  error: {source_file}: {error}")
        console_budget["printed"] = console_budget.get("printed", 0) + 1
    elif console_budget.get("printed", 0) == limit:
        console_budget["printed"] = limit + 1
        print("\n  (suppressing further error lines — see data/ingestion_errors.jsonl)")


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
        "vigente": parsed.get("vigente", True),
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


def _update_search_index(
    collection_slug: str,
    collection_dir: Path,
    entries: List[Dict],
) -> None:
    if os.getenv("SKIP_SEARCH_INDEX", "").lower() in {"1", "true", "yes"}:
        return
    try:
        from rag.search_index import index_collection_entries

        indexed = index_collection_entries(collection_slug, collection_dir, entries)
        print(f"  Search index updated ({indexed:,} acts in FTS)")
    except Exception as exc:
        print(f"  Warning: search index update failed: {exc}")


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
    index_entries: List[Dict] = []
    errors: List[Dict] = []
    console_budget: Dict[str, int] = {"printed": 0}
    pending_truncated = []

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
                truncated = truncated_act_from_member(
                    member_name, raw_xml, zip_path=zip_path
                )
                if truncated:
                    pending_truncated.append(truncated)
                    continue
                error_count += 1
                msg = parsed["error"]
                _emit_error(collection_id, source_label, msg, errors=errors, console_budget=console_budget)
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
            _emit_error(collection_id, source_label, str(e), errors=errors, console_budget=console_budget)
            continue

    recovery: RecoveryResult | None = None
    if pending_truncated:
        print(
            f"\n{len(pending_truncated):,} acts have 1MB-truncated ZIP XML — "
            "recovering via Normattiva API (cached responses reused on retry)..."
        )

        def on_recovery_error(msg: str) -> None:
            _emit_error(collection_id, collection_id, msg, errors=errors, console_budget=console_budget)

        recovery = recover_truncated_acts(
            pending_truncated,
            collection_id=collection_id,
            collection_dir=collection_dir,
            tipo=tipo,
            skip_existing=skip_existing,
            on_error=on_recovery_error,
        )
        processed_count += recovery.processed
        skipped_count += recovery.skipped
        error_count += recovery.errors
        for parsed, md_path in recovery.recovered:
            index_entries.append(_index_entry(parsed, md_path, collection_dir))

    _write_collection_index(collection_id, collection_dir, tipo, index_entries)
    _update_manifest(
        collection_id,
        collection_dir,
        tipo,
        len(index_entries),
        numero_atti=total_in_zip if not limit else None,
    )
    _update_search_index(collection_dir.name, collection_dir, index_entries)

    api_recovered = (recovery.processed + recovery.skipped) if recovery else 0
    print(
        f"\n✓ Ingestion complete for {collection_id}: "
        f"{processed_count:,} new, {api_recovered:,} recovered via API, {skipped_count:,} skipped, "
        f"{error_count:,} errors, {len(index_entries):,} total acts in {collection_dir}"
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