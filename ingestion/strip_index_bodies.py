"""Remove embedded bodies from collection index.json files (metadata only)."""

from __future__ import annotations

import argparse
import json
import os
from pathlib import Path


PROCESSED_DIR = Path(os.getenv("PROCESSED_DIR", "./data/processed"))
INDEX_FILE = "index.json"


def strip_collection_index(collection_dir: Path) -> int:
    index_path = collection_dir / INDEX_FILE
    if not index_path.exists():
        return 0
    index = json.loads(index_path.read_text(encoding="utf-8"))
    removed = 0
    for act in index.get("acts", []):
        if act.pop("body", None) is not None:
            removed += 1
    if removed:
        index_path.write_text(json.dumps(index, ensure_ascii=False, indent=2), encoding="utf-8")
    return removed


def main() -> None:
    parser = argparse.ArgumentParser(description="Strip embedded bodies from index.json files")
    parser.add_argument("--collection", help="Single collection slug (default: all)")
    args = parser.parse_args()

    if args.collection:
        targets = [PROCESSED_DIR / args.collection]
    else:
        targets = [p for p in PROCESSED_DIR.iterdir() if p.is_dir() and (p / INDEX_FILE).exists()]

    total = 0
    for collection_dir in sorted(targets):
        removed = strip_collection_index(collection_dir)
        if removed:
            print(f"{collection_dir.name}: removed body from {removed} acts")
            total += removed
    print(f"Done. Stripped {total} embedded bodies.")


if __name__ == "__main__":
    main()