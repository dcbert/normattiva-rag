"""Build or rebuild the SQLite FTS search index from processed Markdown."""

import argparse
import json
import os
from datetime import datetime, timezone
from pathlib import Path
from typing import Optional

from tqdm import tqdm

from normattiva.config import INDEX_FILE, MANIFEST_FILE, PROCESSED_DIR
from normattiva.core.search.engine import (
    FTSDatabase,
    index_collection_entries,
    load_manifest,
)


def _utc_now() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat()


def build_search_index(
    *,
    collection: Optional[str] = None,
    processed_dir: Path = PROCESSED_DIR,
) -> int:
    fts = FTSDatabase(processed_dir)
    fts.initialize()

    manifest = load_manifest(processed_dir)
    collections = manifest.get("collections") or {}

    if collection:
        slug = None
        for name, meta in collections.items():
            if (
                name.lower() == collection.lower()
                or meta.get("display_name", "").lower() == collection.lower()
            ):
                slug = name
                break
        if not slug:
            raise SystemExit(f"Collection not found in manifest: {collection}")
        collections = {slug: collections[slug]}

    total_indexed = 0
    for slug, meta in collections.items():
        index_rel = meta.get("index_file", f"{slug}/{INDEX_FILE}")
        index_path = processed_dir / index_rel
        if not index_path.exists():
            print(f"Skipping {slug}: missing {index_path}")
            continue

        index = json.loads(index_path.read_text(encoding="utf-8"))
        entries = index.get("acts", [])
        collection_dir = index_path.parent
        display = meta.get("display_name", slug)
        print(f"Indexing {display} ({len(entries):,} acts)...")

        fts.remove_collection(slug)
        indexed = 0
        batch_size = 200
        with tqdm(total=len(entries), desc=slug, unit="act") as bar:
            for offset in range(0, len(entries), batch_size):
                chunk = entries[offset : offset + batch_size]
                indexed += index_collection_entries(
                    slug,
                    collection_dir,
                    chunk,
                    fts=fts,
                    batch_size=batch_size,
                    replace_collection=False,
                )
                bar.update(len(chunk))

        print(f"  ✓ {indexed:,} acts indexed for {slug}")
        total_indexed += indexed

    manifest_path = processed_dir / MANIFEST_FILE
    if manifest_path.exists():
        manifest = load_manifest(processed_dir)
        manifest["search_index"] = {
            "file": "search.db",
            "updated_at": _utc_now(),
            "acts_indexed": total_indexed,
        }
        manifest_path.write_text(
            json.dumps(manifest, ensure_ascii=False, indent=2),
            encoding="utf-8",
        )

    print(f"\n✓ Search index ready: {fts.db_path} ({total_indexed:,} acts)")
    return total_indexed


def main() -> None:
    parser = argparse.ArgumentParser(description="Build SQLite FTS search index")
    parser.add_argument(
        "--collection",
        help="Rebuild only one collection (slug or display name)",
    )
    parser.add_argument(
        "--processed-dir",
        default=os.getenv("PROCESSED_DIR", "./data/processed"),
        help="Processed data directory (default: PROCESSED_DIR or ./data/processed)",
    )
    args = parser.parse_args()

    build_search_index(
        collection=args.collection,
        processed_dir=Path(args.processed_dir),
    )


if __name__ == "__main__":
    main()