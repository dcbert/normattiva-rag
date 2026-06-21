"""Recover truncated (1MB) AKN XML acts from a collection ZIP via Normattiva API."""

from __future__ import annotations

import argparse
import json
import os
from datetime import datetime, timezone
from pathlib import Path
from typing import Dict, List, Optional

from .normattiva_client import NormattivaClient
from .paths import collection_slug
from .pipeline import (
    INDEX_FILE,
    PROCESSED_DIR,
    _index_entry,
    _log_ingestion_error,
    _update_manifest,
    _update_search_index,
    _write_collection_index,
)
from .truncated_recovery import RecoveryResult, recover_truncated_acts, truncated_act_from_member


def _merge_index_entries(
    collection_dir: Path,
    new_entries: List[Dict],
) -> List[Dict]:
    index_path = collection_dir / INDEX_FILE
    existing_by_urn: Dict[str, Dict] = {}
    if index_path.exists():
        index = json.loads(index_path.read_text(encoding="utf-8"))
        for entry in index.get("acts", []):
            urn = entry.get("urn")
            if urn:
                existing_by_urn[urn] = entry

    for entry in new_entries:
        urn = entry.get("urn")
        if urn:
            existing_by_urn[urn] = entry

    return list(existing_by_urn.values())


def recover_collection(
    collection_id: str,
    *,
    tipo: str = "V",
    limit: Optional[int] = None,
    skip_existing: bool = True,
    update_zip: bool = False,
) -> RecoveryResult:
    client = NormattivaClient()
    zip_path = client.download_collection(
        collection_id, formato="AKN", tipo=tipo, update=update_zip
    )

    slug = collection_slug(collection_id)
    collection_dir = PROCESSED_DIR / slug
    collection_dir.mkdir(parents=True, exist_ok=True)

    from .truncated_fallback import ZIP_XML_TRUNCATION_BYTES
    from .truncated_recovery import truncated_act_from_zip_member

    pending = []
    scanned = 0
    no_ids = 0
    at_limit = 0
    print(f"Scanning {zip_path} for 1MB-truncated XML...")
    with client.open_akn_zip(zip_path) as (zip_file, members):
        if limit is not None:
            members = members[:limit]
        for member_name in members:
            scanned += 1
            info = zip_file.getinfo(member_name)
            if info.file_size != ZIP_XML_TRUNCATION_BYTES:
                continue
            at_limit += 1
            act = truncated_act_from_zip_member(
                member_name,
                zip_path=zip_path,
                file_size=info.file_size,
                zip_file=zip_file,
            )
            if act is None:
                no_ids += 1
                continue
            pending.append(act)

    print(
        f"Found {len(pending):,} recoverable truncated acts "
        f"(scanned {scanned:,} XML members; {at_limit:,} at exactly 1 MB; "
        f"{no_ids:,} at 1 MB without identifiers)"
    )
    if not pending:
        if at_limit == 0:
            print(
                "  No XML files are exactly 1 MB in this ZIP. Normattiva no longer "
                "appears to apply the old export cap here. Articles that end mid-sentence "
                "(e.g. \"di cui all'\") are usually a parser issue — re-ingest with "
                "--no-skip-existing after updating akn_parser."
            )
        return RecoveryResult()

    printed_errors = 0

    def on_error(member_name: str, msg: str) -> None:
        nonlocal printed_errors
        _log_ingestion_error(collection_id, member_name, msg)
        if printed_errors < 5:
            print(f"  error: {member_name}: {msg}")
            printed_errors += 1

    result = recover_truncated_acts(
        pending,
        collection_id=collection_id,
        collection_dir=collection_dir,
        tipo=tipo,
        skip_existing=skip_existing,
        on_error=on_error,
    )
    if result.errors > 5:
        print(f"  … and {result.errors - 5:,} more errors (see data/ingestion_errors.jsonl)")

    new_entries = [
        _index_entry(parsed, md_path, collection_dir)
        for parsed, md_path in result.recovered
    ]
    merged = _merge_index_entries(collection_dir, new_entries)
    _write_collection_index(collection_id, collection_dir, tipo, merged)
    _update_manifest(
        collection_id,
        collection_dir,
        tipo,
        len(merged),
        numero_atti=scanned,
    )
    _update_search_index(slug, collection_dir, merged)

    print(
        f"\n✓ Recovery complete for {collection_id}: "
        f"{result.processed:,} new, {result.skipped:,} skipped, "
        f"{result.errors:,} errors, {len(merged):,} acts in index"
    )
    return result


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Recover 1MB-truncated AKN XML via Normattiva dettaglio-atto API",
    )
    parser.add_argument("--collection", required=True, help='e.g. "Regi decreti"')
    parser.add_argument("--tipo", default="V", choices=["V", "O", "M"])
    parser.add_argument("--limit", type=int, default=None, help="Scan only first N XML members")
    parser.add_argument(
        "--no-skip-existing",
        action="store_true",
        help="Re-fetch and overwrite even if markdown already exists",
    )
    parser.add_argument("--update", action="store_true", help="Re-download collection ZIP")
    args = parser.parse_args()

    recover_collection(
        args.collection,
        tipo=args.tipo,
        limit=args.limit,
        skip_existing=not args.no_skip_existing,
        update_zip=args.update,
    )


if __name__ == "__main__":
    main()