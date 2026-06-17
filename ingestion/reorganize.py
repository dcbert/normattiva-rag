"""Reorganize existing flat act files into the hierarchical layout."""

import argparse
import json
import os
import shutil
from datetime import datetime, timezone
from pathlib import Path
from typing import Dict, List, Set

import yaml

from .paths import (
    act_path_from_frontmatter,
    act_year,
    collection_slug,
    emettitore_label,
    tipo_slug,
)


PROCESSED_DIR = Path(os.getenv("PROCESSED_DIR", "./data/processed"))
MANIFEST_FILE = "manifest.json"
INDEX_FILE = "index.json"


def _utc_now() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat()


def _parse_frontmatter(path: Path) -> Dict:
    content = path.read_text(encoding="utf-8")
    if not content.startswith("---"):
        return {}
    parts = content.split("---", 2)
    if len(parts) < 3:
        return {}
    return yaml.safe_load(parts[1]) or {}


def _update_frontmatter(path: Path, updates: Dict) -> None:
    content = path.read_text(encoding="utf-8")
    if not content.startswith("---"):
        return
    parts = content.split("---", 2)
    if len(parts) < 3:
        return
    frontmatter = yaml.safe_load(parts[1]) or {}
    frontmatter.update({k: v for k, v in updates.items() if v is not None})
    new_yaml = yaml.dump(frontmatter, allow_unicode=True, sort_keys=False).strip()
    path.write_text(f"---\n{new_yaml}\n---{parts[2]}", encoding="utf-8")


def _resolve_target(collection_dir: Path, fm: Dict, md_path: Path) -> tuple[Path, str]:
    """Return canonical target path and action: keep | move | drop_duplicate."""
    target = act_path_from_frontmatter(collection_dir, fm)
    if md_path.resolve() == target.resolve():
        return target, "keep"

    if target.exists():
        existing = _parse_frontmatter(target)
        if existing.get("urn") and existing.get("urn") == fm.get("urn"):
            return target, "drop_duplicate"
        alt = target.with_name(
            f"{target.stem}_{fm.get('codice_redazionale') or 'dup'}{target.suffix}"
        )
        return alt, "move"

    return target, "move"


def reorganize_collection(collection_dir: Path, *, dry_run: bool = False) -> int:
    moved = 0
    dropped = 0
    acts_root = collection_dir / "acts"
    if not acts_root.exists():
        return 0

    md_files = sorted(acts_root.rglob("*.md"))
    index_by_urn: Dict[str, Dict] = {}

    for md_path in md_files:
        fm = _parse_frontmatter(md_path)
        target, action = _resolve_target(collection_dir, fm, md_path)

        if action == "drop_duplicate":
            if not dry_run:
                md_path.unlink()
            dropped += 1
            final_path = target
        elif action == "move" and md_path.resolve() != target.resolve():
            if not dry_run:
                target.parent.mkdir(parents=True, exist_ok=True)
                shutil.move(str(md_path), str(target))
            moved += 1
            final_path = target
        else:
            final_path = md_path

        if not dry_run:
            _update_frontmatter(
                final_path,
                {
                    "emettitore": emettitore_label(fm.get("urn")),
                    "tipo_slug": tipo_slug(fm.get("tipo")),
                    "year": act_year(fm.get("data_emanazione")),
                },
            )

        urn = fm.get("urn") or str(final_path)
        index_by_urn[urn] = {
            "urn": fm.get("urn"),
            "titolo": fm.get("titolo"),
            "tipo": fm.get("tipo"),
            "tipo_slug": tipo_slug(fm.get("tipo")),
            "emettitore": emettitore_label(fm.get("urn")),
            "numero": fm.get("numero"),
            "data_emanazione": fm.get("data_emanazione"),
            "year": act_year(fm.get("data_emanazione")),
            "codice_redazionale": fm.get("codice_redazionale"),
            "file": str(final_path.relative_to(collection_dir)),
        }

    if not dry_run and acts_root.exists():
        for child in sorted(acts_root.rglob("*"), reverse=True):
            if child.is_dir() and not any(child.iterdir()):
                child.rmdir()

    index_entries = list(index_by_urn.values())
    if not dry_run and index_entries:
        collection_name = collection_dir.name.replace("_", " ")
        index_path = collection_dir / INDEX_FILE
        if index_path.exists():
            existing = json.loads(index_path.read_text(encoding="utf-8"))
            collection_name = existing.get("collection", collection_name)
        else:
            first_fm = _parse_frontmatter(collection_dir / index_entries[0]["file"])
            collection_name = first_fm.get("collection", collection_name)

        index = {
            "collection": collection_name,
            "path": collection_dir.name,
            "updated_at": _utc_now(),
            "act_count": len(index_entries),
            "structure": "acts/<emettitore>/<tipo>/<year>/<date>_n<numero>.md",
            "acts": index_entries,
        }
        (collection_dir / INDEX_FILE).write_text(
            json.dumps(index, ensure_ascii=False, indent=2),
            encoding="utf-8",
        )

    if dropped:
        print(f"  (removed {dropped} duplicate(s))")
    return moved


def reorganize_all(*, dry_run: bool = False) -> None:
    if not PROCESSED_DIR.exists():
        print("No processed data found.")
        return

    total_moved = 0
    for entry in sorted(PROCESSED_DIR.iterdir()):
        if not entry.is_dir() or entry.name.startswith("."):
            continue
        moved = reorganize_collection(entry, dry_run=dry_run)
        print(f"{'[dry-run] ' if dry_run else ''}{entry.name}: {moved} file(s) relocated")
        total_moved += moved

    if dry_run:
        print(f"\nWould relocate {total_moved} file(s).")
        return

    manifest_path = PROCESSED_DIR / MANIFEST_FILE
    if manifest_path.exists():
        manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
        manifest["updated_at"] = _utc_now()
        manifest["layout"] = "acts/<emettitore>/<tipo>/<year>/<date>_n<numero>.md"
        manifest_path.write_text(
            json.dumps(manifest, ensure_ascii=False, indent=2),
            encoding="utf-8",
        )

    print(f"\n✓ Reorganized {total_moved} file(s).")


def main():
    parser = argparse.ArgumentParser(description="Reorganize processed markdown files")
    parser.add_argument("--collection", help="Only reorganize one collection folder")
    parser.add_argument("--dry-run", action="store_true", help="Show moves without applying")
    args = parser.parse_args()

    if args.collection:
        collection_dir = PROCESSED_DIR / collection_slug(args.collection)
        if not collection_dir.exists():
            collection_dir = PROCESSED_DIR / args.collection.replace(" ", "_")
        moved = reorganize_collection(collection_dir, dry_run=args.dry_run)
        print(f"{'[dry-run] ' if args.dry_run else ''}Moved {moved} file(s) in {collection_dir.name}")
        return

    reorganize_all(dry_run=args.dry_run)


if __name__ == "__main__":
    main()