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
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Dict, List, Optional

from .akn_parser import convert_to_markdown_with_frontmatter, parse_akn_bytes
from .collections import merge_collections_by_name, resolve_ingest_exclusions
from .normattiva_client import NormattivaClient
from .truncated_fallback import extract_act_identifiers
from .truncated_fallback import ZIP_XML_TRUNCATION_BYTES
from .validate import validation_warning
from .truncated_recovery import (
    RecoveryResult,
    recover_truncated_acts,
    truncated_act_from_member,
    truncated_act_from_zip_member,
)
from .paths import (
    act_output_path,
    act_year,
    collection_slug,
    emettitore_label,
    tipo_slug,
    resolve_act_path,
)
from .progress import (
    act_bar,
    emit,
    format_count,
    format_duration,
    log_done,
    log_info,
    log_stage,
    log_warn,
    set_nested_progress,
    task_bar,
    timed_stage,
    update_act_stats,
)


PROCESSED_DIR = Path(os.getenv("PROCESSED_DIR", "./data/processed"))
DATA_DIR = Path(os.getenv("DATA_DIR", "./data"))
ERRORS_LOG = DATA_DIR / "ingestion_errors.jsonl"
MANIFEST_FILE = "manifest.json"
INDEX_FILE = "index.json"
STAGE_COUNT = 5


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
    logged_keys: Optional[set[str]] = None,
    dedup_key: Optional[str] = None,
) -> None:
    if dedup_key is not None and logged_keys is not None:
        if dedup_key in logged_keys:
            return
        logged_keys.add(dedup_key)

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


def _index_entry(
    parsed: Dict,
    md_path: Path,
    collection_dir: Path,
) -> Dict:
    urn = parsed.get("urn")
    titolo = parsed.get("titolo") or ""
    entry = {
        "urn": urn,
        "titolo": titolo,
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
    titolo_lower = titolo.lower()
    if "codice civile" in titolo_lower:
        entry["aliases"] = ["codice civile", "c.c.", "cc"]
    elif "codice di procedura civile" in titolo_lower:
        entry["aliases"] = ["codice di procedura civile", "c.p.c.", "cpc"]
    return entry


def _markdown_body(md_content: str) -> str:
    if md_content.startswith("---"):
        parts = md_content.split("---", 2)
        if len(parts) >= 3:
            return parts[2].strip()
    return md_content.strip()


def _load_existing_index_by_codice(collection_dir: Path) -> Dict[str, Dict]:
    index_path = collection_dir / INDEX_FILE
    if not index_path.exists():
        return {}
    by_codice: Dict[str, Dict] = {}
    for entry in _load_json(index_path).get("acts", []):
        codice = entry.get("codice_redazionale")
        if codice:
            by_codice[codice] = entry
    return by_codice


def _try_skip_existing_act(
    member_name: str,
    collection_dir: Path,
    existing_by_codice: Dict[str, Dict],
) -> Optional[Dict]:
    """Reuse a prior index entry when the markdown file is already on disk."""
    ids = extract_act_identifiers(member_name)
    if not ids:
        return None
    entry = existing_by_codice.get(ids["codice_redazionale"])
    if not entry or not entry.get("file"):
        return None
    if not (collection_dir / entry["file"]).exists():
        return None
    return entry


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
    *,
    incremental: bool = True,
    insert_only: bool = False,
    step: int = STAGE_COUNT,
) -> float:
    """Update the SQLite FTS index. Returns elapsed seconds (0 if skipped)."""
    if os.getenv("SKIP_SEARCH_INDEX", "").lower() in {"1", "true", "yes"}:
        log_stage(step, STAGE_COUNT, "Search index")
        log_info("Skipped (SKIP_SEARCH_INDEX is set)", indent=1)
        return 0.0
    if not entries:
        log_stage(step, STAGE_COUNT, "Search index")
        log_info("No new or changed acts — FTS index unchanged", indent=1)
        return 0.0

    mode = "incremental update" if incremental else "full rebuild"
    log_stage(
        step,
        STAGE_COUNT,
        f"Search index ({mode} for {format_count(len(entries))} acts)",
    )
    t0 = time.perf_counter()
    try:
        from normattiva.core.search.engine import index_collection_entries

        indexed = index_collection_entries(
            collection_slug,
            collection_dir,
            entries,
            replace_collection=not incremental,
            insert_only=insert_only,
            show_progress=True,
        )
        elapsed = time.perf_counter() - t0
        log_done(
            f"Indexed {format_count(indexed)} acts in {collection_dir.parent / 'search.db'}",
            elapsed,
        )
        return elapsed
    except Exception as exc:
        log_warn(f"Search index update failed: {exc}")
        return time.perf_counter() - t0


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
    nested_progress: bool = False,
    progress_position: Optional[int] = 1,
    logged_validation_warnings: Optional[set[str]] = None,
) -> Path:
    """Download a collection, parse AKN, and save as Markdown files."""
    client = client or NormattivaClient()
    run_started = time.perf_counter()

    slug = collection_slug(collection_id)
    collection_dir = PROCESSED_DIR / slug

    emit(f"\n{'=' * 72}")
    emit(f"Collection: {collection_id}")
    emit(f"  Slug:     {slug}")
    emit(f"  Tipo:     {tipo}  |  Output: {collection_dir}")
    emit(f"  Mode:     {'skip existing files' if skip_existing else 're-process all files'}")
    if limit:
        emit(f"  Limit:    first {format_count(limit)} acts only (test run)")
    emit(f"{'=' * 72}")

    with timed_stage(1, STAGE_COUNT, "Resolve collection ZIP") as zip_t0:
        zip_path = client.download_collection(
            collection_id, formato="AKN", tipo=tipo, update=update
        )
        zip_mb = zip_path.stat().st_size / (1024 * 1024)
        cache_note = "reused cache" if not update and zip_path.exists() else "ready"
        log_done(
            f"{zip_path.name} ({zip_mb:.1f} MB, {cache_note})",
            time.perf_counter() - zip_t0,
        )

    acts_dir = collection_dir / "acts"
    acts_dir.mkdir(parents=True, exist_ok=True)
    existing_by_codice = _load_existing_index_by_codice(collection_dir) if skip_existing else {}

    processed_count = 0
    skipped_count = 0
    error_count = 0
    index_entries: List[Dict] = []
    changed_entries: List[Dict] = []
    errors: List[Dict] = []
    console_budget: Dict[str, int] = {"printed": 0}
    pending_truncated = []
    truncated_count = 0
    total_in_zip = 0
    bar_position = progress_position if nested_progress else None
    bar_leave = not nested_progress

    with timed_stage(2, STAGE_COUNT, "Parse AKN XML and write Markdown") as parse_t0:
        with client.open_akn_zip(zip_path) as (zip_file, xml_members):
            total_in_zip = len(xml_members)
            acts_target = min(total_in_zip, limit) if limit else total_in_zip
            log_info(f"{format_count(total_in_zip)} XML files in ZIP", indent=1)
            if skip_existing and existing_by_codice:
                log_info(
                    f"{format_count(len(existing_by_codice))} acts already indexed — "
                    "will fast-skip when markdown exists on disk",
                    indent=1,
                )
            if limit:
                xml_members = xml_members[:limit]
                log_info(f"Processing first {format_count(limit)} acts only", indent=1)

            with act_bar(
                xml_members,
                desc="Acts",
                total=acts_target,
                position=bar_position,
                leave=bar_leave,
            ) as bar:
                for act_idx, member_name in enumerate(bar, start=1):
                    source_label = f"{zip_path.name}:{member_name}"
                    try:
                        if skip_existing:
                            cached_entry = _try_skip_existing_act(
                                member_name, collection_dir, existing_by_codice
                            )
                            if cached_entry is not None:
                                skipped_count += 1
                                index_entries.append(cached_entry)
                                if act_idx % 500 == 0 or act_idx == acts_target:
                                    update_act_stats(
                                        bar,
                                        new=processed_count,
                                        skipped=skipped_count,
                                        errors=error_count,
                                        truncated=truncated_count,
                                    )
                                continue

                        member_info = zip_file.getinfo(member_name)
                        if member_info.file_size == ZIP_XML_TRUNCATION_BYTES:
                            truncated = truncated_act_from_zip_member(
                                member_name,
                                zip_path=zip_path,
                                file_size=member_info.file_size,
                                zip_file=zip_file,
                            )
                            if truncated:
                                pending_truncated.append(truncated)
                                truncated_count += 1
                                if act_idx % 500 == 0 or act_idx == acts_target:
                                    update_act_stats(
                                        bar,
                                        new=processed_count,
                                        skipped=skipped_count,
                                        errors=error_count,
                                        truncated=truncated_count,
                                    )
                                continue
                            error_count += 1
                            _emit_error(
                                collection_id,
                                source_label,
                                "1MB-truncated XML without recoverable identifiers",
                                errors=errors,
                                console_budget=console_budget,
                            )
                            if act_idx % 500 == 0 or act_idx == acts_target:
                                update_act_stats(
                                    bar,
                                    new=processed_count,
                                    skipped=skipped_count,
                                    errors=error_count,
                                    truncated=truncated_count,
                                )
                            continue

                        raw_xml = zip_file.read(member_name)
                        parsed = parse_akn_bytes(raw_xml, source_label)
                        if parsed.get("error"):
                            truncated = truncated_act_from_member(
                                member_name, raw_xml, zip_path=zip_path
                            )
                            if truncated:
                                pending_truncated.append(truncated)
                                truncated_count += 1
                                if act_idx % 500 == 0 or act_idx == acts_target:
                                    update_act_stats(
                                        bar,
                                        new=processed_count,
                                        skipped=skipped_count,
                                        errors=error_count,
                                        truncated=truncated_count,
                                    )
                                continue
                            error_count += 1
                            msg = parsed["error"]
                            _emit_error(
                                collection_id,
                                source_label,
                                msg,
                                errors=errors,
                                console_budget=console_budget,
                            )
                            if act_idx % 500 == 0 or act_idx == acts_target:
                                update_act_stats(
                                    bar,
                                    new=processed_count,
                                    skipped=skipped_count,
                                    errors=error_count,
                                    truncated=truncated_count,
                                )
                            continue

                        incomplete = validation_warning(parsed, raw_xml_size=len(raw_xml))
                        if incomplete:
                            _log_ingestion_error(
                                collection_id,
                                source_label,
                                incomplete,
                                errors=errors,
                                logged_keys=logged_validation_warnings,
                                dedup_key=member_name,
                            )

                        md_path = resolve_act_path(
                            act_output_path(collection_dir, parsed),
                            overwrite=not skip_existing,
                        )

                        if skip_existing and md_path.exists():
                            skipped_count += 1
                            entry = _index_entry(parsed, md_path, collection_dir)
                            index_entries.append(entry)
                            if parsed.get("codice_redazionale"):
                                existing_by_codice[parsed["codice_redazionale"]] = entry
                            if act_idx % 500 == 0 or act_idx == acts_target:
                                update_act_stats(
                                    bar,
                                    new=processed_count,
                                    skipped=skipped_count,
                                    errors=error_count,
                                    truncated=truncated_count,
                                )
                            continue

                        md_content = convert_to_markdown_with_frontmatter(
                            parsed,
                            md_path,
                            collection=collection_id,
                            formato_richiesta=tipo,
                        )
                        processed_count += 1
                        entry = _index_entry(parsed, md_path, collection_dir)
                        index_entries.append(entry)
                        changed_entries.append(entry)
                        if parsed.get("codice_redazionale"):
                            existing_by_codice[parsed["codice_redazionale"]] = entry

                    except Exception as e:
                        error_count += 1
                        _emit_error(
                            collection_id,
                            source_label,
                            str(e),
                            errors=errors,
                            console_budget=console_budget,
                        )

                    if act_idx % 50 == 0 or act_idx == acts_target:
                        update_act_stats(
                            bar,
                            new=processed_count,
                            skipped=skipped_count,
                            errors=error_count,
                            truncated=truncated_count,
                        )

        log_done(
            f"{format_count(processed_count)} new, {format_count(skipped_count)} skipped, "
            f"{format_count(truncated_count)} truncated, {format_count(error_count)} errors",
            time.perf_counter() - parse_t0,
        )
        if truncated_count:
            log_info(
                "Truncated acts queued for API recovery (identifiers only, no 1MB payloads in memory)",
                indent=1,
            )
            if truncated_count >= 1000:
                log_warn(
                    f"Stage 3 will call the Normattiva API for {format_count(truncated_count)} acts — "
                    "this may take hours; responses are cached under data/cache/atto_detail/",
                    indent=1,
                )

    recovery: RecoveryResult | None = None
    with timed_stage(3, STAGE_COUNT, "Recover truncated acts via Normattiva API") as recovery_t0:
        if pending_truncated:
            log_info(
                f"{format_count(len(pending_truncated))} acts hit the 1 MB ZIP export limit",
                indent=1,
            )
            log_info("Fetching full text from API (cached under data/cache/atto_detail/)", indent=1)

            def on_recovery_error(member_name: str, msg: str) -> None:
                _emit_error(
                    collection_id,
                    member_name,
                    msg,
                    errors=errors,
                    console_budget=console_budget,
                )

            recovery = recover_truncated_acts(
                pending_truncated,
                collection_id=collection_id,
                collection_dir=collection_dir,
                tipo=tipo,
                skip_existing=skip_existing,
                on_error=on_recovery_error,
                show_progress=True,
                progress_position=bar_position,
            )
            processed_count += recovery.processed
            skipped_count += recovery.skipped
            error_count += recovery.errors
            for parsed, md_path in recovery.recovered:
                index_entries.append(_index_entry(parsed, md_path, collection_dir))
            for parsed, md_path in recovery.newly_recovered:
                if md_path.exists():
                    changed_entries.append(_index_entry(parsed, md_path, collection_dir))
            log_done(
                f"{format_count(recovery.processed)} new, {format_count(recovery.skipped)} skipped, "
                f"{format_count(recovery.errors)} errors",
                time.perf_counter() - recovery_t0,
            )
        else:
            log_info(
                "No 1 MB-truncated ZIP members — API recovery skipped "
                "(truncated article text in markdown needs a parser fix + re-ingest)",
                indent=1,
            )

    with timed_stage(4, STAGE_COUNT, "Write index.json and manifest") as metadata_t0:
        _write_collection_index(collection_id, collection_dir, tipo, index_entries)
        _update_manifest(
            collection_id,
            collection_dir,
            tipo,
            len(index_entries),
            numero_atti=total_in_zip if not limit else None,
        )
        log_done(
            f"index.json ({format_count(len(index_entries))} acts) and manifest.json updated",
            time.perf_counter() - metadata_t0,
        )

    _update_search_index(
        collection_dir.name,
        collection_dir,
        changed_entries,
        incremental=True,
        insert_only=skip_existing,
        step=5,
    )

    api_recovered = (recovery.processed + recovery.skipped) if recovery else 0
    total_elapsed = time.perf_counter() - run_started
    emit(f"\n{'─' * 72}")
    emit(f"✓ {collection_id} complete in {format_duration(total_elapsed)}")
    emit(f"  New markdown:     {format_count(processed_count)}")
    emit(f"  Skipped existing: {format_count(skipped_count)}")
    if truncated_count:
        emit(f"  Truncated (API):  {format_count(truncated_count)}")
    if api_recovered:
        emit(f"  API recovered:    {format_count(api_recovered)}")
    emit(f"  Errors:           {format_count(error_count)}")
    emit(f"  Total in index:   {format_count(len(index_entries))}")
    emit(f"  Output:           {collection_dir}")
    if errors:
        emit(f"  Error log:        {ERRORS_LOG}")
    emit(f"{'─' * 72}")
    return collection_dir


def run_all_collections(
    limit: Optional[int] = None,
    skip_existing: bool = True,
    exclude: Optional[List[str]] = None,
    include: Optional[List[str]] = None,
    update: bool = False,
) -> None:
    """Download and process all predefined Normattiva collections."""
    run_started = time.perf_counter()
    client = NormattivaClient()
    raw = client.list_predefined_collections()
    collections = merge_collections_by_name(raw)
    exclude_set = resolve_ingest_exclusions(exclude=exclude, include=include)

    selected = [
        c for c in collections
        if c["nomeCollezione"].strip().lower() not in exclude_set
    ]

    total_expected = sum(c.get("numeroAtti") or 0 for c in selected)
    set_nested_progress(True)

    emit(f"\n{'=' * 72}")
    emit("Normattiva full corpus ingestion")
    emit(f"  Collections:  {format_count(len(selected))}")
    emit(f"  Expected acts: {format_count(total_expected)} (API counts)")
    emit(f"  Output:       {PROCESSED_DIR}")
    emit(f"  Mode:         {'skip existing files' if skip_existing else 're-process all files'}")
    if exclude_set:
        emit(f"  Excluded:     {', '.join(sorted(exclude_set))}")
    emit(f"{'=' * 72}")

    failures: List[str] = []
    logged_validation_warnings: set[str] = set()
    try:
        with task_bar(
            selected,
            desc="Collections",
            unit="collection",
            leave=True,
            position=0,
        ) as bar:
            for collection in bar:
                name = collection["nomeCollezione"]
                tipo = collection["formatoCollezione"]
                expected = collection.get("numeroAtti") or 0
                bar.set_postfix_str(f"{name[:36]} (~{format_count(expected)})", refresh=True)
                try:
                    run_collection_ingestion(
                        name,
                        tipo=tipo,
                        limit=limit,
                        skip_existing=skip_existing,
                        update=update,
                        client=client,
                        nested_progress=True,
                        progress_position=1,
                        logged_validation_warnings=logged_validation_warnings,
                    )
                except Exception as e:
                    emit(f"\n✗ Failed collection {name}: {e}")
                    failures.append(name)
    finally:
        set_nested_progress(False)

    total_elapsed = time.perf_counter() - run_started
    emit(f"\n{'=' * 72}")
    if failures:
        emit(
            f"Completed in {format_duration(total_elapsed)} with "
            f"{format_count(len(failures))} failure(s): {', '.join(failures)}"
        )
    else:
        emit(
            f"✓ All {format_count(len(selected))} collections ingested in "
            f"{format_duration(total_elapsed)}"
        )
    emit(f"{'=' * 72}")


def main():
    parser = argparse.ArgumentParser(description="Normattiva RAG Filesystem Ingestion")
    parser.add_argument(
        "--collection",
        help="Collection name (e.g. 'Codici', 'Decreti Legislativi')",
    )
    parser.add_argument(
        "--all",
        action="store_true",
        help="Ingest all predefined collections (historical/repealed collections excluded by default)",
    )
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
        help="Additional collection names to skip when using --all",
    )
    parser.add_argument(
        "--include",
        nargs="*",
        default=[],
        help="Re-include default-skipped collections when using --all",
    )
    args = parser.parse_args()

    if args.all:
        run_all_collections(
            limit=args.limit,
            skip_existing=not args.no_skip_existing,
            exclude=args.exclude,
            include=args.include,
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